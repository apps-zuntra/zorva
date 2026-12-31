"""Automated tests for audio retention cleanup and DELETE /meetings/{id}/audio."""

import os
import time

import pytest
from fastapi.testclient import TestClient

from app.api.auth import rate_limiter
from app.config import settings
from app.database import BotState, db
from app.main import app
from app.processing import delete_old_audio


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Isolate SQLite DB and meeting artifacts under pytest tmp_path."""
    monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(db, "db_path", tmp_path / "test_audio_retention.db")
    db.init_db()
    rate_limiter._failures.clear()
    return tmp_path


def _signup_and_create_meeting(email: str) -> tuple[TestClient, str]:
    """Create a user, logged-in TestClient, and an owned IDLE meeting."""
    client = TestClient(app)
    signup_res = client.post(
        "/system/signup",
        json={
            "full_name": "Retention Tester",
            "email": email,
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_res.status_code == 201
    create_res = client.post("/meetings", json={"meet_url": "https://meet.google.com/ret-test-mtg"})
    assert create_res.status_code == 201
    return client, create_res.json()["id"]


def test_delete_audio_keeps_transcript(isolated_db):
    client, meeting_id = _signup_and_create_meeting("ret_keep@example.com")
    meeting_dir = db.ensure_meeting_folders(meeting_id)
    audio_file = meeting_dir / "audio" / "meeting_upload.webm"
    transcript_file = meeting_dir / "transcript" / "transcript.txt"
    notes_file = meeting_dir / "notes" / "notes.md"
    audio_file.write_bytes(b"fake-webm-audio")
    transcript_file.write_text("[00:00:01] Me: hello", encoding="utf-8")
    notes_file.write_text("# Notes\n- hello", encoding="utf-8")
    db.update_artifacts(
        meeting_id,
        audio_path=str(audio_file),
        transcript_txt_path=str(transcript_file),
        notes_path=str(notes_file),
    )
    db.update_status(meeting_id, BotState.COMPLETED)

    res = client.delete(f"/meetings/{meeting_id}/audio")
    assert res.status_code == 200
    assert res.json()["removed"] >= 1
    assert not audio_file.exists()
    assert transcript_file.exists()
    assert notes_file.exists()
    assert db.get_meeting(meeting_id).audio_path == ""


def test_delete_audio_running_meeting_conflicts(isolated_db):
    client, meeting_id = _signup_and_create_meeting("ret_conflict@example.com")
    meeting_dir = db.ensure_meeting_folders(meeting_id)
    audio_file = meeting_dir / "audio" / "meeting_upload.webm"
    audio_file.write_bytes(b"fake-webm-audio")
    db.update_status(meeting_id, BotState.TRANSCRIBING)

    res = client.delete(f"/meetings/{meeting_id}/audio")
    assert res.status_code == 409
    assert res.json()["detail"] == "Wait until processing has finished."
    assert audio_file.exists()


def test_delete_audio_other_user_gets_404(isolated_db):
    _client_a, meeting_id = _signup_and_create_meeting("ret_owner@example.com")
    meeting_dir = db.ensure_meeting_folders(meeting_id)
    audio_file = meeting_dir / "audio" / "meeting_upload.webm"
    audio_file.write_bytes(b"fake-webm-audio")
    db.update_status(meeting_id, BotState.COMPLETED)

    client_b = TestClient(app)
    signup_b = client_b.post(
        "/system/signup",
        json={
            "full_name": "Other User",
            "email": "ret_other@example.com",
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_b.status_code == 201

    res = client_b.delete(f"/meetings/{meeting_id}/audio")
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()
    assert audio_file.exists()


def test_audio_route_404_after_delete(isolated_db):
    client, meeting_id = _signup_and_create_meeting("ret_get404@example.com")
    meeting_dir = db.ensure_meeting_folders(meeting_id)
    audio_file = meeting_dir / "audio" / "meeting_upload.webm"
    audio_file.write_bytes(b"fake-webm-audio")
    db.update_artifacts(meeting_id, audio_path=str(audio_file))
    db.update_status(meeting_id, BotState.COMPLETED)

    assert client.get(f"/meetings/{meeting_id}/audio").status_code == 200
    assert client.delete(f"/meetings/{meeting_id}/audio").status_code == 200
    assert client.get(f"/meetings/{meeting_id}/audio").status_code == 404


def test_delete_old_audio_removes_only_old_files(isolated_db):
    m = db.create_meeting("https://meet.google.com/ret-old-new")
    meeting_dir = db.ensure_meeting_folders(m.id)
    old_audio = meeting_dir / "audio" / "old.webm"
    new_audio = meeting_dir / "audio" / "new.webm"
    notes_file = meeting_dir / "notes" / "notes.md"
    old_audio.write_bytes(b"old")
    new_audio.write_bytes(b"new")
    notes_file.write_text("# Keep me", encoding="utf-8")

    old_mtime = time.time() - (10 * 86400)
    os.utime(old_audio, (old_mtime, old_mtime))

    assert delete_old_audio(0) == 0
    assert old_audio.exists()
    assert new_audio.exists()

    assert delete_old_audio(5) == 1
    assert not old_audio.exists()
    assert new_audio.exists()
    assert notes_file.exists()


def test_startup_retention_runs(isolated_db, monkeypatch):
    m = db.create_meeting("https://meet.google.com/ret-sta-rtup")
    meeting_dir = db.ensure_meeting_folders(m.id)
    old_audio = meeting_dir / "audio" / "old.webm"
    old_audio.write_bytes(b"old")
    old_mtime = time.time() - (10 * 86400)
    os.utime(old_audio, (old_mtime, old_mtime))

    monkeypatch.setattr(settings, "audio_retention_days", 5)
    with TestClient(app):
        pass
    assert not old_audio.exists()

    monkeypatch.setattr(
        "app.main.delete_old_audio",
        lambda _days: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    with TestClient(app):
        pass
