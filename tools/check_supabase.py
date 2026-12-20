"""Verify Supabase Postgres operations end-to-end using throwaway database rows."""
import secrets
import shutil
import sys
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.database import BotState, db


def _redact(text: str) -> str:
    """Strip any configured secret or connection URL from error output."""
    out = text
    for secret in (
        settings.supabase_db_url,
        settings.supabase_service_role_key,
        settings.supabase_url,
    ):
        if secret:
            out = out.replace(secret, "<redacted>")
    return out


def _require_methods(*names: str) -> bool:
    return all(callable(getattr(db, name, None)) for name in names)


class _Skip(Exception):
    pass


def main() -> int:
    if settings.db_provider.lower() != "supabase":
        print("DB_PROVIDER is not supabase - nothing checked")
        return 1

    db.init_db()

    passed = 0
    failed = 0

    user_id = None
    meeting_id = None
    folder_id = None
    template_id = None
    token_hash = None

    def run_check(name: str, required_methods: tuple[str, ...], fn) -> None:
        nonlocal passed, failed
        if not _require_methods(*required_methods):
            print(f"SKIP {name}")
            return
        try:
            fn()
            passed += 1
            print(f"PASS {name}")
        except _Skip as exc:
            print(f"SKIP {name}: {exc}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}: {_redact(f'{type(exc).__name__}: {exc}')}")

    suffix = secrets.token_hex(6)
    test_email = f"zorva-check-{suffix}@example.invalid"

    try:
        def check_create_user() -> None:
            nonlocal user_id
            user = db.create_user(
                email=test_email,
                full_name="Zorva Check",
                password_hash="check-hash",
                salt="check-salt",
            )
            assert user and user.id
            user_id = user.id
            fetched = db.get_user_by_email(test_email)
            assert fetched and fetched.id == user_id

        def check_create_meeting() -> None:
            nonlocal meeting_id
            assert user_id, "user was not created"
            meeting = db.create_meeting(
                meet_url="https://meet.google.com/zorva-check",
                user_id=user_id,
                title=f"Zorva Check {suffix}",
            )
            assert meeting and meeting.id
            meeting_id = meeting.id

        def check_get_meeting() -> None:
            assert meeting_id, "meeting was not created"
            fetched = db.get_meeting(meeting_id)
            assert fetched and fetched.id == meeting_id
            assert fetched.user_id == user_id

        def check_list_meetings() -> None:
            assert user_id and meeting_id, "meeting was not created"
            rows = db.list_meetings(user_id=user_id)
            assert meeting_id in [m.id for m in rows]

        def check_update_status() -> None:
            assert meeting_id, "meeting was not created"
            updated = db.update_status(
                meeting_id,
                BotState.MEETING_ENDED,
                ended_at=datetime.now(timezone.utc).isoformat(),
            )
            assert updated and updated.status == BotState.MEETING_ENDED

        def check_update_artifacts() -> None:
            assert meeting_id, "meeting was not created"
            sample_path = f"check/{meeting_id}/audio/meeting_upload.webm"
            updated = db.update_artifacts(meeting_id, audio_path=sample_path)
            assert updated and updated.audio_path == sample_path

        def check_fail_stuck_meetings() -> None:
            assert meeting_id, "meeting was not created"
            stuck = (
                BotState.MEETING_ENDED.value,
                BotState.TRANSCRIBING.value,
                BotState.GENERATING_NOTES.value,
                BotState.GENERATING_SUMMARY.value,
            )
            n = db._run(
                "SELECT COUNT(*) AS n FROM meetings WHERE status IN (?, ?, ?, ?) AND id != ?",
                stuck + (meeting_id,),
                one=True,
            )["n"]
            if n > 0:
                raise _Skip(f"{n} real meeting(s) are mid-processing, not touching them")
            completed = db.create_meeting(
                meet_url="https://meet.google.com/zorva-check-completed",
                user_id=user_id,
                title=f"Zorva Check Completed {suffix}",
            )
            completed_id = completed.id
            try:
                db.update_status(completed_id, BotState.COMPLETED)
                count = db.fail_stuck_meetings()
                assert count >= 1
                refetched = db.get_meeting(meeting_id)
                assert refetched and refetched.status == BotState.ERROR
                assert "restarted" in (refetched.error_message or "")
                unchanged = db.get_meeting(completed_id)
                assert unchanged and unchanged.status == BotState.COMPLETED
            finally:
                try:
                    db.purge_meeting(completed_id)
                except Exception:
                    pass
                shutil.rmtree(settings.meetings_dir / completed_id, ignore_errors=True)

        def check_reset_for_retry() -> None:
            assert meeting_id, "meeting was not created"
            current = db.get_meeting(meeting_id)
            if not current or current.status != BotState.ERROR:
                db.update_status(meeting_id, BotState.ERROR, error_message="check")
            assert db.reset_for_retry(meeting_id) == 1
            refetched = db.get_meeting(meeting_id)
            assert refetched and refetched.status == BotState.MEETING_ENDED
            assert refetched.error_message is None
            assert db.reset_for_retry(meeting_id) == 0

        def check_soft_delete_and_restore() -> None:
            assert user_id and meeting_id, "meeting was not created"
            trashed = db.update_meeting_fields(
                meeting_id,
                deleted_at=datetime.now(timezone.utc).isoformat(),
            )
            assert trashed and trashed.deleted_at is not None
            assert meeting_id not in [m.id for m in db.list_meetings(user_id=user_id, trashed=False)]
            assert meeting_id in [m.id for m in db.list_meetings(user_id=user_id, trashed=True)]

            restored = db.update_meeting_fields(meeting_id, deleted_at=None)
            assert restored and restored.deleted_at is None
            assert meeting_id in [m.id for m in db.list_meetings(user_id=user_id, trashed=False)]

        def check_folder_and_duplicate_add() -> None:
            nonlocal folder_id
            assert user_id and meeting_id, "meeting was not created"
            folder = db.create_folder(user_id, f"Zorva Check Folder {suffix}")
            assert folder and folder["id"]
            folder_id = folder["id"]
            db.add_note_to_folder(folder_id, meeting_id)
            db.add_note_to_folder(folder_id, meeting_id)
            refetched = db.get_folder(folder_id, user_id)
            assert refetched and refetched["note_count"] == 1
            in_folder = db.list_meetings(user_id=user_id, folder_id=folder_id)
            assert meeting_id in [m.id for m in in_folder]

        def check_user_template() -> None:
            nonlocal template_id
            assert user_id, "user was not created"
            tpl = db.create_user_template(
                user_id,
                f"Check Template {suffix}",
                "Temporary check template",
                "[]",
            )
            assert tpl and tpl["id"]
            template_id = tpl["id"]
            fetched = db.get_user_template(template_id, user_id)
            assert fetched and fetched["id"] == template_id
            assert db.delete_user_template(template_id, user_id) is True
            assert db.get_user_template(template_id, user_id) is None
            template_id = None

        def check_session() -> None:
            nonlocal token_hash
            assert user_id, "user was not created"
            token_hash = secrets.token_hex(32)
            expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            db.create_session(token_hash, user_id, expires_at)
            row = db.get_session(token_hash)
            assert row and row["user_id"] == user_id
            assert db.delete_session(token_hash) is True
            assert db.get_session(token_hash) is None
            token_hash = None

        run_check("create_user", ("create_user", "get_user_by_email"), check_create_user)
        run_check("create_meeting", ("create_meeting",), check_create_meeting)
        run_check("get_meeting", ("get_meeting",), check_get_meeting)
        run_check("list_meetings", ("list_meetings",), check_list_meetings)
        run_check("update_status", ("update_status",), check_update_status)
        run_check("update_artifacts", ("update_artifacts",), check_update_artifacts)
        run_check("fail_stuck_meetings", ("fail_stuck_meetings",), check_fail_stuck_meetings)
        run_check("reset_for_retry", ("reset_for_retry",), check_reset_for_retry)
        run_check("soft_delete_and_restore", ("update_meeting_fields", "list_meetings"), check_soft_delete_and_restore)
        run_check(
            "folder_and_duplicate_add",
            ("create_folder", "add_note_to_folder", "get_folder", "list_meetings"),
            check_folder_and_duplicate_add,
        )
        run_check(
            "user_template",
            ("create_user_template", "get_user_template", "delete_user_template"),
            check_user_template,
        )
        run_check("session", ("create_session", "get_session", "delete_session"), check_session)
    finally:
        # Delete children before parents so foreign keys stay clean even after partial failures.
        if token_hash and _require_methods("delete_session"):
            try:
                db.delete_session(token_hash)
            except Exception:
                pass
        if template_id and user_id and _require_methods("delete_user_template"):
            try:
                db.delete_user_template(template_id, user_id)
            except Exception:
                pass
        if folder_id and meeting_id and _require_methods("remove_note_from_folder"):
            try:
                db.remove_note_from_folder(folder_id, meeting_id)
            except Exception:
                pass
        if folder_id and user_id and _require_methods("delete_folder"):
            try:
                db.delete_folder(folder_id, user_id)
            except Exception:
                pass
        if meeting_id and _require_methods("purge_meeting"):
            try:
                db.purge_meeting(meeting_id)
            except Exception:
                pass
        if meeting_id:
            shutil.rmtree(settings.meetings_dir / meeting_id, ignore_errors=True)
        if user_id and _require_methods("_run"):
            try:
                db._run("DELETE FROM users WHERE id = ?", (user_id,), write=True)
            except Exception:
                pass

    print(f"{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
