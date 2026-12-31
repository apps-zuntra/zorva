"""Tests for POST /meetings/{meeting_id}/rename-speaker."""

import json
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
    monkeypatch.setattr(db, "db_path", tmp_path / "test_speaker_rename.db")
    db.init_db()
    rate_limiter._failures.clear()
    return tmp_path


def _signup_and_create_meeting(email: str) -> tuple[TestClient, str]:
    """Create a user, logged-in TestClient, and an owned meeting."""
    client = TestClient(app)
    res = client.post(
        "/system/signup",
        json={
            "full_name": "Rename Tester",
            "email": email,
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert res.status_code == 201
    created = client.post("/meetings", json={"meet_url": "https://meet.google.com/ren-test-mtg"})
    assert created.status_code == 201
    return client, created.json()["id"]


def _seed_meeting_files(meeting_id: str, status: BotState = BotState.COMPLETED) -> dict[str, Path]:
    """Populate all five artifact files and update meeting paths + status."""
    mdir = db.ensure_meeting_folders(meeting_id)
    txt_path = mdir / "transcript" / "transcript.txt"
    json_path = mdir / "transcript" / "transcript.json"
    notes_path = mdir / "notes" / "notes.md"
    summary_path = mdir / "summary" / "summary.md"
    lines_path = mdir / "notes" / "enhanced_lines.json"

    txt_content = (
        "[00:01] Them 1: Hello everyone, Them 1 is here.\n"
        "[00:05] Them 10: Hi Them 1, nice to meet you.\n"
        "[00:09] Priya: Let us begin.\n"
        "[00:12] Me: Sounds good.\n"
    )
    json_content = {
        "text": txt_content,
        "segments": [
            {"start": 1.0, "end": 4.0, "speaker": "Them 1", "text": "Hello everyone, Them 1 is here."},
            {"start": 5.0, "end": 8.0, "speaker": "Them 10", "text": "Hi Them 1, nice to meet you."},
            {"start": 9.0, "end": 11.0, "speaker": "Priya", "text": "Let us begin."},
            {"start": 12.0, "end": 14.0, "speaker": "Me", "text": "Sounds good."},
        ],
    }
    notes_content = "# Notes\n\n- Them 1 introduced the agenda.\n- Them 10 shared updates.\n- Priya led the review.\n"
    summary_content = "Them 1 opened the call, Them 10 gave status, and Priya wrapped up."
    lines_content = [
        {
            "id": "l1",
            "text": "Them 1 introduced the agenda while Them 10 listened.",
            "section": "Summary for Them 1 and Them 10",
            "from_user_note": False,
            "quotes": [
                {"start_ms": 1000, "speaker": "Them 1", "text": "Hello everyone, Them 1 is here."},
                {"start_ms": 5000, "speaker": "Them 10", "text": "Hi Them 1, nice to meet you."},
            ],
        },
        {
            "id": "l2",
            "text": "Priya led the review.",
            "section": "Priya",
            "from_user_note": False,
            "quotes": [{"start_ms": 9000, "speaker": "Priya", "text": "Let us begin."}],
        },
    ]

    txt_path.write_text(txt_content, encoding="utf-8")
    json_path.write_text(json.dumps(json_content, ensure_ascii=False), encoding="utf-8")
    notes_path.write_text(notes_content, encoding="utf-8")
    summary_path.write_text(summary_content, encoding="utf-8")
    lines_path.write_text(json.dumps(lines_content, ensure_ascii=False), encoding="utf-8")

    db.update_artifacts(
        meeting_id,
        transcript_txt_path=str(txt_path),
        transcript_json_path=str(json_path),
        notes_path=str(notes_path),
        summary_path=str(summary_path),
    )
    db.update_meeting_fields(meeting_id, my_notes="Them 1 personal note")
    db.update_status(meeting_id, status)
    return {
        "txt": txt_path,
        "json": json_path,
        "notes": notes_path,
        "summary": summary_path,
        "lines": lines_path,
    }


def test_rename_generic_speaker_updates_all_five_files(isolated_db):
    client, meeting_id = _signup_and_create_meeting("owner1@example.com")
    files = _seed_meeting_files(meeting_id)

    res = client.post(
        f"/meetings/{meeting_id}/rename-speaker",
        json={"old": "Them 1", "new": r"Alex\1"},
    )
    assert res.status_code == 200

    txt = files["txt"].read_text(encoding="utf-8")
    assert r"[00:01] Alex\1: Hello everyone, Them 1 is here." in txt
    assert "[00:05] Them 10: Hi Them 1, nice to meet you." in txt

    jdata = json.loads(files["json"].read_text(encoding="utf-8"))
    assert jdata["segments"][0]["speaker"] == r"Alex\1"
    assert jdata["segments"][1]["speaker"] == "Them 10"
    assert r"[00:01] Alex\1: Hello everyone, Them 1 is here." in jdata["text"]
    assert "[00:05] Them 10: Hi Them 1, nice to meet you." in jdata["text"]

    notes = files["notes"].read_text(encoding="utf-8")
    assert r"Alex\1 introduced the agenda." in notes
    assert "Them 10 shared updates." in notes

    summary = files["summary"].read_text(encoding="utf-8")
    assert r"Alex\1 opened the call, Them 10 gave status" in summary

    lines = json.loads(files["lines"].read_text(encoding="utf-8"))
    assert lines[0]["text"] == r"Alex\1 introduced the agenda while Them 10 listened."
    assert lines[0]["section"] == r"Summary for Alex\1 and Them 10"
    assert lines[0]["quotes"][0]["speaker"] == r"Alex\1"
    assert lines[0]["quotes"][0]["text"] == r"Hello everyone, Alex\1 is here."
    assert lines[0]["quotes"][1]["speaker"] == "Them 10"
    assert lines[0]["quotes"][1]["text"] == r"Hi Alex\1, nice to meet you."

    assert db.get_meeting(meeting_id).my_notes == "Them 1 personal note"


def test_rename_plain_name_leaves_notes_untouched(isolated_db):
    client, meeting_id = _signup_and_create_meeting("owner2@example.com")
    files = _seed_meeting_files(meeting_id)
    notes_before = files["notes"].read_text(encoding="utf-8")
    summary_before = files["summary"].read_text(encoding="utf-8")
    lines_before = files["lines"].read_text(encoding="utf-8")

    res = client.post(
        f"/meetings/{meeting_id}/rename-speaker",
        json={"old": "Priya", "new": "Priya K"},
    )
    assert res.status_code == 200

    assert "[00:09] Priya K: Let us begin." in files["txt"].read_text(encoding="utf-8")
    jdata = json.loads(files["json"].read_text(encoding="utf-8"))
    assert jdata["segments"][2]["speaker"] == "Priya K"
    assert "[00:09] Priya K: Let us begin." in jdata["text"]

    assert files["notes"].read_text(encoding="utf-8") == notes_before
    assert files["summary"].read_text(encoding="utf-8") == summary_before
    assert files["lines"].read_text(encoding="utf-8") == lines_before


@pytest.mark.parametrize(
    "payload",
    [
        {"old": "", "new": "Priya"},
        {"old": "   ", "new": "Priya"},
        {"old": "Them 1", "new": ""},
        {"old": "Them 1", "new": "   "},
        {"old": "Them 1", "new": " Them 1 "},
        {"old": "Them 1", "new": "x" * 41},
        {"old": "Them 1", "new": "Alex: Smith"},
        {"old": "Them 1", "new": "Alex [1]"},
        {"old": "Them 1", "new": "Alex]"},
        {"old": "Them 1", "new": "Alex\nSmith"},
        {"old": "Them 1", "new": "Alex\x00Smith"},
        {"old": "me", "new": "Alex"},
        {"old": "YOU", "new": "Alex"},
        {"old": "Them 1", "new": "Me"},
        {"old": "Them 1", "new": "you"},
    ],
)
def test_rename_speaker_400_validation(isolated_db, payload):
    client, meeting_id = _signup_and_create_meeting("val400@example.com")
    _seed_meeting_files(meeting_id)

    res = client.post(f"/meetings/{meeting_id}/rename-speaker", json=payload)
    assert res.status_code == 400


def test_rename_speaker_404_unknown_old(isolated_db):
    client, meeting_id = _signup_and_create_meeting("u404@example.com")
    _seed_meeting_files(meeting_id)

    res = client.post(
        f"/meetings/{meeting_id}/rename-speaker",
        json={"old": "Them 99", "new": "Nobody"},
    )
    assert res.status_code == 404


def test_rename_speaker_409_duplicate_new_case_insensitive(isolated_db):
    client, meeting_id = _signup_and_create_meeting("u409dup@example.com")
    _seed_meeting_files(meeting_id)

    res = client.post(
        f"/meetings/{meeting_id}/rename-speaker",
        json={"old": "Them 1", "new": "priya"},
    )
    assert res.status_code == 409


@pytest.mark.parametrize("status", [BotState.IDLE, BotState.TRANSCRIBING, BotState.ERROR])
def test_rename_speaker_409_when_not_completed(isolated_db, status):
    client, meeting_id = _signup_and_create_meeting(f"u409_{status.value}@example.com")
    _seed_meeting_files(meeting_id, status=status)

    res = client.post(
        f"/meetings/{meeting_id}/rename-speaker",
        json={"old": "Them 1", "new": "Alex"},
    )
    assert res.status_code == 409


def test_rename_speaker_404_for_other_users_meeting(isolated_db):
    _client_a, meeting_id = _signup_and_create_meeting("owner_a@example.com")
    _seed_meeting_files(meeting_id)

    client_b = TestClient(app)
    signup_b = client_b.post(
        "/system/signup",
        json={
            "full_name": "Other User",
            "email": "other_b@example.com",
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_b.status_code == 201

    res = client_b.post(
        f"/meetings/{meeting_id}/rename-speaker",
        json={"old": "Them 1", "new": "Alex"},
    )
    assert res.status_code == 404
