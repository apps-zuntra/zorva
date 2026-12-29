"""Tests for chunked live upload endpoints, extension token scoping, and incoming cleanup."""

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.auth import rate_limiter
from app.config import settings
from app.database import BotState, db
from app.main import app
from app.processing import delete_old_incoming


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    """Isolate SQLite DB and meeting artifacts under pytest tmp_path."""
    monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(db, "db_path", tmp_path / "test_chunked_upload.db")
    db.init_db()
    rate_limiter._failures.clear()
    return tmp_path


def _signup_user(email: str) -> TestClient:
    client = TestClient(app)
    res = client.post(
        "/system/signup",
        json={
            "full_name": "Chunk Tester",
            "email": email,
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert res.status_code == 201
    return client


def _create_meeting(client: TestClient, headers=None) -> str:
    res = client.post(
        "/meetings",
        json={"meet_url": "https://meet.google.com/abc-defg-hij", "title": "Chunked"},
        headers=headers or {},
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_chunked_upload_happy_path_with_extension_token(isolated_db, monkeypatch):
    recorded = {}

    def fake_pp(meeting_id, dest):
        recorded["meeting_id"] = meeting_id
        recorded["dest"] = dest

    monkeypatch.setattr("app.api.routes.run_post_processing", fake_pp)

    login_client = _signup_user("chunk_ok@example.com")
    ext_token = login_client.post("/system/extension-token").json()["token"]
    headers = {"Authorization": f"Bearer {ext_token}", "x-enforce-auth": "true"}

    ext_client = TestClient(app)
    upload_id = "rec-1700000000000"
    p0 = b"a" * 1500
    p1 = b"b" * 1500
    p2 = b"c" * 500
    total = len(p0) + len(p1) + len(p2)

    assert ext_client.post(f"/uploads/{upload_id}/parts/0", content=p0, headers=headers).status_code == 200
    assert ext_client.post(f"/uploads/{upload_id}/parts/1", content=p1, headers=headers).status_code == 200
    assert ext_client.post(f"/uploads/{upload_id}/parts/2", content=p2, headers=headers).status_code == 200

    meeting_id = _create_meeting(ext_client, headers=headers)
    comp = ext_client.post(
        f"/meetings/{meeting_id}/upload-complete",
        json={"upload_id": upload_id, "parts": 3, "bytes": total},
        headers=headers,
    )
    assert comp.status_code == 202
    assert comp.json()["status"] == BotState.MEETING_ENDED.value

    dest = settings.meetings_dir / meeting_id / "audio" / "meeting_upload.webm"
    assert dest.read_bytes() == p0 + p1 + p2
    assert (settings.meetings_dir / meeting_id / "source.txt").read_text(encoding="utf-8") == "EXTENSION"
    assert recorded["meeting_id"] == meeting_id
    assert recorded["dest"] == dest
    assert login_client.get(f"/meetings/{meeting_id}").json()["source"] == "EXTENSION"

    # Incoming parts folder was deleted after completion
    user_id = db.get_meeting(meeting_id).user_id
    assert not (settings.meetings_dir.parent / "incoming" / user_id / upload_id).exists()


def test_chunked_upload_missing_part_returns_400(isolated_db):
    client = _signup_user("chunk_missing@example.com")
    meeting_id = _create_meeting(client)
    upload_id = "rec-1700000000001"

    assert client.post(f"/uploads/{upload_id}/parts/0", content=b"a" * 2048).status_code == 200
    assert client.post(f"/uploads/{upload_id}/parts/2", content=b"b" * 2048).status_code == 200

    res = client.post(
        f"/meetings/{meeting_id}/upload-complete",
        json={"upload_id": upload_id, "parts": 3, "bytes": 4096},
    )
    assert res.status_code == 400


def test_chunked_upload_wrong_size_returns_400(isolated_db):
    client = _signup_user("chunk_size@example.com")
    meeting_id = _create_meeting(client)
    upload_id = "rec-1700000000002"

    assert client.post(f"/uploads/{upload_id}/parts/0", content=b"a" * 2500).status_code == 200

    res = client.post(
        f"/meetings/{meeting_id}/upload-complete",
        json={"upload_id": upload_id, "parts": 1, "bytes": 2499},
    )
    assert res.status_code == 400


def test_chunked_upload_bad_upload_id_returns_400(isolated_db):
    client = _signup_user("chunk_badid@example.com")
    meeting_id = _create_meeting(client)

    for bad_id in ("bad-id", "rec-123", "rec-1700000000000abc"):
        assert client.post(f"/uploads/{bad_id}/parts/0", content=b"a" * 10).status_code == 400
        assert client.delete(f"/uploads/{bad_id}").status_code == 400
        assert client.post(
            f"/meetings/{meeting_id}/upload-complete",
            json={"upload_id": bad_id, "parts": 1, "bytes": 10},
        ).status_code == 400


def test_chunked_upload_isolated_per_user(isolated_db):
    client_a = _signup_user("chunk_a@example.com")
    client_b = _signup_user("chunk_b@example.com")
    upload_id = "rec-1700000000003"

    assert client_a.post(f"/uploads/{upload_id}/parts/0", content=b"a" * 3000).status_code == 200

    meeting_b = _create_meeting(client_b)
    # User B cannot complete with User A's upload_id
    res_b = client_b.post(
        f"/meetings/{meeting_b}/upload-complete",
        json={"upload_id": upload_id, "parts": 1, "bytes": 3000},
    )
    assert res_b.status_code == 400

    # User B deleting upload_id must not delete User A's parts
    assert client_b.delete(f"/uploads/{upload_id}").status_code == 200
    meeting_a = _create_meeting(client_a)
    res_a = client_a.post(
        f"/meetings/{meeting_a}/upload-complete",
        json={"upload_id": upload_id, "parts": 1, "bytes": 3000},
    )
    assert res_a.status_code == 202


def test_chunked_upload_non_idle_meeting_returns_409(isolated_db):
    client = _signup_user("chunk_409@example.com")
    meeting_id = _create_meeting(client)
    upload_id = "rec-1700000000004"

    assert client.post(f"/uploads/{upload_id}/parts/0", content=b"a" * 3000).status_code == 200
    db.update_status(meeting_id, BotState.RECORDING)

    res = client.post(
        f"/meetings/{meeting_id}/upload-complete",
        json={"upload_id": upload_id, "parts": 1, "bytes": 3000},
    )
    assert res.status_code == 409


def test_chunked_upload_delete_removes_parts(isolated_db):
    client = _signup_user("chunk_del@example.com")
    meeting_id = _create_meeting(client)
    upload_id = "rec-1700000000005"

    assert client.post(f"/uploads/{upload_id}/parts/0", content=b"a" * 3000).status_code == 200
    user_id = db.get_meeting(meeting_id).user_id
    part_dir = settings.meetings_dir.parent / "incoming" / user_id / upload_id
    assert (part_dir / "0.part").is_file()

    del_res = client.delete(f"/uploads/{upload_id}")
    assert del_res.status_code == 200
    assert not part_dir.exists()


def test_delete_old_incoming_cleans_stale_folders(isolated_db):
    incoming_root = settings.meetings_dir.parent / "incoming" / "user-1"
    old_dir = incoming_root / "rec-1700000000006"
    new_dir = incoming_root / "rec-1700000000007"
    old_dir.mkdir(parents=True)
    new_dir.mkdir(parents=True)
    (old_dir / "0.part").write_bytes(b"old")
    (new_dir / "0.part").write_bytes(b"new")

    three_days_ago = time.time() - 3 * 86400
    os.utime(old_dir, (three_days_ago, three_days_ago))

    removed = delete_old_incoming(2)
    assert removed == 1
    assert not old_dir.exists()
    assert new_dir.exists()
