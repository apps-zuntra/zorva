"""Automated tests for stuck-meeting recovery on startup and /retry-processing."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.auth import rate_limiter
from app.config import settings
from app.database import BotState, db
from app.main import app


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Isolate SQLite DB and meeting artifacts under pytest tmp_path."""
    monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(db, "db_path", tmp_path / "test_processing_recovery.db")
    db.init_db()
    rate_limiter._failures.clear()
    return tmp_path


def _signup_and_create_meeting(email: str) -> tuple[TestClient, str]:
    """Create a user, logged-in TestClient, and an owned IDLE meeting."""
    client = TestClient(app)
    signup_res = client.post(
        "/system/signup",
        json={
            "full_name": "Recovery Tester",
            "email": email,
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_res.status_code == 201
    create_res = client.post("/meetings", json={"meet_url": "https://meet.google.com/rec-test-mtg"})
    assert create_res.status_code == 201
    return client, create_res.json()["id"]


def _patch_run_post_processing(monkeypatch) -> list[tuple[str, Path]]:
    """Patch app.api.routes.run_post_processing and record calls."""
    calls: list[tuple[str, Path]] = []

    def recorder(meeting_id: str, dest: Path) -> None:
        calls.append((meeting_id, dest))

    monkeypatch.setattr("app.api.routes.run_post_processing", recorder)
    return calls


def test_fail_stuck_meetings_marks_only_processing_states(isolated_db):
    stuck_states = [
        BotState.MEETING_ENDED,
        BotState.TRANSCRIBING,
        BotState.GENERATING_NOTES,
        BotState.GENERATING_SUMMARY,
    ]
    stuck_ids = []
    for st in stuck_states:
        m = db.create_meeting("https://meet.google.com/stu-ck00-aaa")
        db.update_status(m.id, st)
        stuck_ids.append(m.id)

    completed_m = db.create_meeting("https://meet.google.com/don-e000-bbb")
    db.update_status(completed_m.id, BotState.COMPLETED)

    idle_m = db.create_meeting("https://meet.google.com/idl-e000-ccc")

    error_m = db.create_meeting("https://meet.google.com/err-or00-ddd")
    db.update_status(error_m.id, BotState.ERROR, error_message="own error")

    stopped_m = db.create_meeting("https://meet.google.com/stp-ped0-eee")
    db.update_status(stopped_m.id, BotState.STOPPED)

    changed = db.fail_stuck_meetings()
    assert changed == 4

    for mid in stuck_ids:
        got = db.get_meeting(mid)
        assert got.status == BotState.ERROR
        assert "restarted" in (got.error_message or "")

    assert db.get_meeting(completed_m.id).status == BotState.COMPLETED
    assert db.get_meeting(idle_m.id).status == BotState.IDLE
    assert db.get_meeting(stopped_m.id).status == BotState.STOPPED

    kept_err = db.get_meeting(error_m.id)
    assert kept_err.status == BotState.ERROR
    assert kept_err.error_message == "own error"


def test_reset_for_retry_only_from_error(isolated_db):
    err_m = db.create_meeting("https://meet.google.com/res-et00-aaa")
    db.update_status(err_m.id, BotState.ERROR, error_message="boom")

    assert db.reset_for_retry(err_m.id) == 1
    got = db.get_meeting(err_m.id)
    assert got.status == BotState.MEETING_ENDED
    assert got.error_message is None

    done_m = db.create_meeting("https://meet.google.com/res-et00-bbb")
    db.update_status(done_m.id, BotState.COMPLETED)

    assert db.reset_for_retry(done_m.id) == 0
    assert db.get_meeting(done_m.id).status == BotState.COMPLETED


def test_retry_processing_starts_processing(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("retry_ok@example.com")
    db.update_status(meeting_id, BotState.ERROR, error_message="previous failure")

    meeting_dir = db.ensure_meeting_folders(meeting_id)
    audio_file = meeting_dir / "audio" / "meeting_upload.webm"
    audio_file.write_bytes(b"fake-webm-audio-data")

    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(f"/meetings/{meeting_id}/retry-processing")
    assert res.status_code == 202
    assert res.json()["status"] == BotState.MEETING_ENDED.value

    updated = db.get_meeting(meeting_id)
    assert updated.status == BotState.MEETING_ENDED
    assert updated.error_message is None
    assert calls == [(meeting_id, audio_file)]


def test_retry_processing_rejects_non_error_meeting(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("retry_idle@example.com")
    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(f"/meetings/{meeting_id}/retry-processing")
    assert res.status_code == 409
    assert res.json()["detail"] == "Only failed meetings can be retried."
    assert calls == []


def test_retry_processing_needs_a_recording(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("retry_no_audio@example.com")
    db.update_status(meeting_id, BotState.ERROR, error_message="boom")
    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(f"/meetings/{meeting_id}/retry-processing")
    assert res.status_code == 404
    assert res.json()["detail"] == "No recording found for this meeting."
    assert db.get_meeting(meeting_id).status == BotState.ERROR
    assert calls == []


def test_retry_processing_other_user_gets_404(isolated_db, monkeypatch):
    _client_a, meeting_id = _signup_and_create_meeting("retry_owner@example.com")
    db.update_status(meeting_id, BotState.ERROR, error_message="boom")

    client_b = TestClient(app)
    signup_b = client_b.post(
        "/system/signup",
        json={
            "full_name": "Other User",
            "email": "retry_other@example.com",
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_b.status_code == 201
    calls = _patch_run_post_processing(monkeypatch)

    res = client_b.post(f"/meetings/{meeting_id}/retry-processing")
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()
    assert db.get_meeting(meeting_id).status == BotState.ERROR
    assert calls == []


def test_startup_marks_stuck_meetings_as_error(isolated_db):
    m = db.create_meeting("https://meet.google.com/str-tup0-aaa")
    db.update_status(m.id, BotState.TRANSCRIBING)

    with TestClient(app):
        pass

    updated = db.get_meeting(m.id)
    assert updated.status == BotState.ERROR
    assert "restarted" in (updated.error_message or "")
