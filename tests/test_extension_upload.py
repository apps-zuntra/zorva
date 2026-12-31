"""Automated tests verifying browser extension CSRF origin validation."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.processing as processing_mod
from app.api.auth import hash_session_token, rate_limiter, verify_csrf_origin
from app.audio.processor import AudioProcessor, AudioProcessorException
from app.config import settings
from app.database import BotState, MeetingPlatform, db
from app.main import app
from app.transcription.deepgram_service import DeepgramService


def make_post_request(origin: str, host: str = "localhost:8000") -> Request:
    """Build a minimal POST Request from a hand-made ASGI scope."""
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/meetings",
        "headers": [
            (b"origin", origin.encode("latin-1")),
            (b"host", host.encode("latin-1")),
        ],
    }
    return Request(scope)


def test_csrf_allows_listed_extension(monkeypatch):
    monkeypatch.setattr(settings, "extension_ids", "abc")
    request = make_post_request("chrome-extension://abc")
    verify_csrf_origin(request)


def test_csrf_blocks_unknown_extension(monkeypatch):
    monkeypatch.setattr(settings, "extension_ids", "abc")
    request = make_post_request("chrome-extension://zzz")
    with pytest.raises(HTTPException) as exc_info:
        verify_csrf_origin(request)
    assert exc_info.value.status_code == 403
    assert "Unknown extension" in exc_info.value.detail


def _make_utterance(start: float, end: float, transcript: str, channel: int, speaker: int) -> dict:
    """Build a Deepgram utterance item for unit tests."""
    return {
        "start": start,
        "end": end,
        "transcript": transcript,
        "channel": channel,
        "speaker": speaker,
        "confidence": 0.9,
    }


def _make_dg_response(utterances: list) -> dict:
    """Build a minimal Deepgram JSON payload."""
    return {
        "metadata": {"duration": 10},
        "results": {"utterances": utterances, "channels": [{}]},
    }


def _patch_deepgram_post(monkeypatch) -> dict:
    """Monkeypatch httpx.post in deepgram_service to capture headers and params."""
    recorded = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return _make_dg_response([])

    def fake_post(url, **kwargs):
        recorded["headers"] = kwargs.get("headers")
        recorded["params"] = kwargs.get("params")
        return FakeResponse()

    monkeypatch.setattr("app.transcription.deepgram_service.httpx.post", fake_post)
    return recorded


def test_parse_multichannel_labels():
    data = _make_dg_response([
        _make_utterance(5.0, 6.0, "I agree", channel=0, speaker=0),
        _make_utterance(1.0, 2.0, "Hello everyone", channel=1, speaker=0),
    ])

    result = DeepgramService._parse(data, True)

    assert [seg["start"] for seg in result["segments"]] == [1.0, 5.0]
    assert [seg["speaker"] for seg in result["segments"]] == ["Them 1", "Me"]


def test_parse_diarization_inside_tab_channel():
    data = _make_dg_response([
        _make_utterance(1.0, 2.0, "First", channel=1, speaker=0),
        _make_utterance(2.0, 3.0, "Second", channel=1, speaker=1),
        _make_utterance(3.0, 4.0, "Third", channel=1, speaker=2),
        _make_utterance(4.0, 5.0, "Local mic", channel=0, speaker=0),
    ])

    result = DeepgramService._parse(data, True)

    assert [seg["speaker"] for seg in result["segments"]] == ["Them 1", "Them 2", "Them 3", "Me"]


def test_parse_mic_with_two_speakers():
    data = _make_dg_response([
        _make_utterance(1.0, 2.0, "First person on mic", channel=0, speaker=0),
        _make_utterance(3.0, 4.0, "Second person on mic", channel=0, speaker=1),
    ])

    result = DeepgramService._parse(data, True)

    assert [seg["speaker"] for seg in result["segments"]] == ["Me 1", "Me 2"]


def test_convert_requires_ffmpeg(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    with pytest.raises(AudioProcessorException) as exc_info:
        AudioProcessor.convert_to_wav_mono_16k(tmp_path / "x.webm")

    assert "ffmpeg" in str(exc_info.value).lower()


def test_deepgram_webm_uses_webm_content_type_and_multichannel(monkeypatch, tmp_path):
    recorded = _patch_deepgram_post(monkeypatch)
    path = tmp_path / "a.webm"
    path.write_bytes(b"webm-test-bytes")

    DeepgramService(api_key="k").transcribe(path, multichannel=True)

    assert recorded["headers"]["Content-Type"] == "audio/webm"
    assert recorded["params"]["multichannel"] == "true"


def test_deepgram_wav_default_unchanged(monkeypatch, tmp_path):
    recorded = _patch_deepgram_post(monkeypatch)
    path = tmp_path / "a.wav"
    path.write_bytes(b"wav-test-bytes")

    DeepgramService(api_key="k").transcribe(path)

    assert recorded["headers"]["Content-Type"] == "audio/wav"
    assert "multichannel" not in recorded["params"]


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Isolate SQLite DB and meeting artifacts under pytest tmp_path."""
    monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(db, "db_path", tmp_path / "test_extension_upload.db")
    db.init_db()
    rate_limiter._failures.clear()
    return tmp_path


def _setup_upload_meeting(tmp_path: Path) -> tuple[str, Path]:
    """Create a meeting row and dummy meeting_upload.webm file inside tmp_path."""
    meeting = db.create_meeting(meet_url="https://meet.google.com/abc-defg-hij")
    meeting_dir = db.ensure_meeting_folders(meeting.id)
    audio_path = meeting_dir / "audio" / "meeting_upload.webm"
    audio_path.write_bytes(b"fake-webm-audio")
    return meeting.id, audio_path


def _patch_processing_services(monkeypatch, transcribe_fn) -> None:
    """Replace transcriber and ollama_service on app.processing with test doubles."""
    class FakeTranscriber:
        def transcribe(self, path, **kwargs):
            return transcribe_fn(path, **kwargs)

        def save_transcript_files(self, result, target_dir):
            target_dir.mkdir(parents=True, exist_ok=True)
            txt_path = target_dir / "transcript.txt"
            json_path = target_dir / "transcript.json"
            txt_path.write_text(result["text"], encoding="utf-8")
            json_path.write_text(json.dumps(result), encoding="utf-8")
            return txt_path, json_path

    class FakeOllama:
        def generate_notes(self, transcript_text):
            return f"# Notes\n\n{transcript_text}"

        def generate_summary(self, transcript_text):
            return f"Summary: {transcript_text}"

    monkeypatch.setattr(processing_mod, "transcriber", FakeTranscriber())
    monkeypatch.setattr(processing_mod, "ollama_service", FakeOllama())


def test_processing_happy_path(isolated_db, monkeypatch):
    meeting_id, audio_path = _setup_upload_meeting(isolated_db)
    seen_kwargs = {}

    def fake_transcribe(_path, **kwargs):
        seen_kwargs.update(kwargs)
        return {"text": "[00:00:01] Me: hello", "segments": [], "provider": "fake"}

    _patch_processing_services(monkeypatch, fake_transcribe)

    processing_mod.run_post_processing(meeting_id, audio_path)

    updated = db.get_meeting(meeting_id)
    assert seen_kwargs.get("multichannel") is True
    assert updated.status == BotState.COMPLETED
    assert updated.transcript_txt_path and Path(updated.transcript_txt_path).exists()
    assert updated.transcript_json_path and Path(updated.transcript_json_path).exists()
    assert updated.notes_path and Path(updated.notes_path).exists()
    assert updated.summary_path and Path(updated.summary_path).exists()


def test_processing_transcription_failure(isolated_db, monkeypatch):
    meeting_id, audio_path = _setup_upload_meeting(isolated_db)

    def failing_transcribe(_path, **_kwargs):
        raise RuntimeError("boom")

    _patch_processing_services(monkeypatch, failing_transcribe)

    processing_mod.run_post_processing(meeting_id, audio_path)

    updated = db.get_meeting(meeting_id)
    assert updated.status == BotState.ERROR
    assert "Transcription failed" in (updated.error_message or "")


def test_processing_no_speech_sets_error(isolated_db, monkeypatch):
    meeting_id, audio_path = _setup_upload_meeting(isolated_db)

    def silent_transcribe(_path, **_kwargs):
        return {"text": "[00:00:00] (No speech detected in audio)", "segments": [], "provider": "fake"}

    _patch_processing_services(monkeypatch, silent_transcribe)

    processing_mod.run_post_processing(meeting_id, audio_path)

    updated = db.get_meeting(meeting_id)
    assert updated.status == BotState.ERROR
    assert "No speech" in (updated.error_message or "")


def _signup_and_create_meeting(email: str) -> tuple[TestClient, str]:
    """Create a user, logged-in TestClient, and an owned IDLE meeting."""
    client = TestClient(app)
    signup_res = client.post(
        "/system/signup",
        json={
            "full_name": "Extension Tester",
            "email": email,
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_res.status_code == 201
    create_res = client.post("/meetings", json={"meet_url": "https://meet.google.com/ext-test-mtg"})
    assert create_res.status_code == 201
    return client, create_res.json()["id"]


def _patch_run_post_processing(monkeypatch) -> list[tuple[str, Path]]:
    """Patch app.api.routes.run_post_processing and record calls."""
    calls: list[tuple[str, Path]] = []

    def recorder(meeting_id: str, dest: Path) -> None:
        calls.append((meeting_id, dest))

    monkeypatch.setattr("app.api.routes.run_post_processing", recorder)
    return calls


def test_upload_rejects_unknown_type(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("u1@example.com")
    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 3000,
        headers={"Content-Type": "text/plain"},
    )

    audio_dir = settings.meetings_dir / meeting_id / "audio"
    assert res.status_code == 415
    assert list(audio_dir.glob("meeting_upload*")) == []
    assert calls == []


def test_upload_rejects_tiny_file(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("u2@example.com")
    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 100,
        headers={"Content-Type": "audio/webm"},
    )

    audio_dir = settings.meetings_dir / meeting_id / "audio"
    assert res.status_code == 400
    assert not (audio_dir / "meeting_upload.webm").exists()
    assert calls == []


def test_upload_too_large(isolated_db, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    client, meeting_id = _signup_and_create_meeting("u3@example.com")
    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 5000,
        headers={"Content-Type": "audio/webm"},
    )

    audio_dir = settings.meetings_dir / meeting_id / "audio"
    assert res.status_code == 413
    assert list(audio_dir.glob("meeting_upload*")) == []
    assert calls == []


def test_upload_ok_starts_processing(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("u4@example.com")
    calls = _patch_run_post_processing(monkeypatch)

    res = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 5120,
        headers={"Content-Type": "audio/webm;codecs=opus"},
    )

    assert res.status_code == 202
    assert res.json()["status"] == BotState.MEETING_ENDED.value

    updated = db.get_meeting(meeting_id)
    assert updated.status == BotState.MEETING_ENDED
    assert updated.audio_path is not None
    dest = Path(updated.audio_path)
    assert dest.exists()
    assert dest.name == "meeting_upload.webm"
    assert calls == [(meeting_id, dest)]


def test_upload_twice_conflicts(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("u5@example.com")
    _patch_run_post_processing(monkeypatch)

    first = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 5120,
        headers={"Content-Type": "audio/webm;codecs=opus"},
    )
    assert first.status_code == 202

    second = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 5120,
        headers={"Content-Type": "audio/webm;codecs=opus"},
    )
    assert second.status_code == 409
    assert "already has a recording" in second.json()["detail"]


def test_audio_route_serves_webm(isolated_db):
    client, meeting_id = _signup_and_create_meeting("audio_webm@example.com")
    audio_file = settings.meetings_dir / meeting_id / "audio" / "meeting_upload.webm"
    audio_file.parent.mkdir(parents=True, exist_ok=True)
    audio_file.write_bytes(b"fake-webm-audio-data")

    res = client.get(f"/meetings/{meeting_id}/audio")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("audio/webm")

    head_res = client.head(f"/meetings/{meeting_id}/audio")
    assert head_res.status_code == 200


def test_audio_route_404_without_recording(isolated_db):
    client, meeting_id = _signup_and_create_meeting("audio_missing@example.com")

    res = client.get(f"/meetings/{meeting_id}/audio")
    assert res.status_code == 404


def test_upload_404_for_other_users_meeting(isolated_db, monkeypatch):
    _client_a, meeting_id = _signup_and_create_meeting("owner_a@example.com")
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
    calls = _patch_run_post_processing(monkeypatch)

    res = client_b.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 5120,
        headers={"Content-Type": "audio/webm"},
    )

    audio_dir = settings.meetings_dir / meeting_id / "audio"
    assert res.status_code == 404
    assert db.get_meeting(meeting_id).status == BotState.IDLE
    assert list(audio_dir.glob("meeting_upload*")) == []
    assert calls == []


def test_rejected_upload_leaves_meeting_idle(isolated_db, monkeypatch):
    client, meeting_id = _signup_and_create_meeting("idle_check@example.com")
    _patch_run_post_processing(monkeypatch)

    res = client.post(
        f"/meetings/{meeting_id}/upload-audio",
        content=b"x" * 100,
        headers={"Content-Type": "audio/webm"},
    )

    assert res.status_code == 400
    assert db.get_meeting(meeting_id).status == BotState.IDLE


def test_extension_token_works_as_bearer(isolated_db):
    client, meeting_id = _signup_and_create_meeting("ext_bearer@example.com")
    tok_res = client.post("/system/extension-token")
    assert tok_res.status_code == 200
    token = tok_res.json().get("token")
    assert token

    bearer_client = TestClient(app)
    res = bearer_client.get(
        "/system/auth-status",
        headers={"Authorization": f"Bearer {token}", "x-enforce-auth": "true"},
    )
    assert res.status_code == 200
    assert res.json()["is_signed_in"] is True


def test_extension_token_requires_login(isolated_db):
    anon = TestClient(app)
    res = anon.post("/system/extension-token", headers={"x-enforce-auth": "true"})
    assert res.status_code == 401


def test_extension_token_is_not_stored_in_plain_text(isolated_db):
    client, _meeting_id = _signup_and_create_meeting("ext_hash@example.com")
    res = client.post("/system/extension-token")
    assert res.status_code == 200
    raw_token = res.json()["token"]

    row = db.get_session(hash_session_token(raw_token))
    assert row is not None
    assert all(raw_token not in str(v) for v in row.values())


def test_create_meeting_accepts_raw_meet_tab_url_and_title(isolated_db):
    client = TestClient(app)
    signup_res = client.post(
        "/system/signup",
        json={
            "full_name": "Extension Tester",
            "email": "h4@example.com",
            "password": "SecurePass123!",
            "confirm_password": "SecurePass123!",
        },
    )
    assert signup_res.status_code == 201

    meet_url = "https://meet.google.com/abc-defg-hij?authuser=1"
    title = "Meet - abc-defg-hij"
    res = client.post("/meetings", json={"meet_url": meet_url, "title": title})
    assert res.status_code == 201
    data = res.json()
    assert data["meet_url"] == meet_url
    assert data["title"] == title
    assert data["platform"] == MeetingPlatform.GOOGLE_MEET.value
    assert data["status"] == BotState.IDLE.value


def _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id: str, *, fail_notes: bool, fail_summary: bool):
    def fake_transcribe(audio_path, multichannel=False):
        return {"text": "[00:00:01] Speaker: Hello world from test.", "provider": "mock"}

    def fake_save_transcript(result, transcript_dir):
        transcript_dir.mkdir(parents=True, exist_ok=True)
        txt = transcript_dir / "transcript.txt"
        js = transcript_dir / "transcript.json"
        txt.write_text(result["text"], encoding="utf-8")
        js.write_text("{}", encoding="utf-8")
        return txt, js

    def fake_notes(transcript):
        if fail_notes:
            raise RuntimeError("secret-notes-exc")
        return "# Notes\n- Point"

    def fake_summary(transcript):
        if fail_summary:
            raise RuntimeError("secret-summary-exc")
        return "Summary text"

    monkeypatch.setattr(processing_mod.transcriber, "transcribe", fake_transcribe)
    monkeypatch.setattr(processing_mod.transcriber, "save_transcript_files", fake_save_transcript)
    monkeypatch.setattr(processing_mod.ollama_service, "generate_notes", fake_notes)
    monkeypatch.setattr(processing_mod.ollama_service, "generate_summary", fake_summary)

    audio = tmp_path / "meeting_upload.wav"
    audio.write_bytes(b"RIFF")
    processing_mod.run_post_processing(meeting_id, audio)
    return db.get_meeting(meeting_id)


def test_post_processing_notes_failure_sets_warning(isolated_db, monkeypatch, tmp_path):
    _client, meeting_id = _signup_and_create_meeting("pp_notes_fail@example.com")
    m = _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id, fail_notes=True, fail_summary=False)
    assert m.status == BotState.COMPLETED
    assert m.error_message == "Notes could not be generated. The transcript is saved. Press Enhance to try again."
    assert "secret-notes-exc" not in m.error_message


def test_post_processing_summary_failure_sets_warning(isolated_db, monkeypatch, tmp_path):
    _client, meeting_id = _signup_and_create_meeting("pp_summary_fail@example.com")
    m = _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id, fail_notes=False, fail_summary=True)
    assert m.status == BotState.COMPLETED
    assert m.error_message == "The summary could not be generated. Your transcript and notes are saved."
    assert "secret-summary-exc" not in m.error_message


def test_post_processing_notes_and_summary_failure_sets_warning(isolated_db, monkeypatch, tmp_path):
    _client, meeting_id = _signup_and_create_meeting("pp_both_fail@example.com")
    m = _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id, fail_notes=True, fail_summary=True)
    assert m.status == BotState.COMPLETED
    assert m.error_message == "Notes and the summary could not be generated. The transcript is saved. Press Enhance to create notes."


def test_enhance_clears_completed_error_message(isolated_db, monkeypatch, tmp_path):
    client, meeting_id = _signup_and_create_meeting("pp_enhance_clear@example.com")
    m = _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id, fail_notes=True, fail_summary=False)
    assert m.error_message

    monkeypatch.setattr(
        "app.api.notepad_routes._llm",
        lambda prompt: json.dumps({"lines": [{"text": "Action item", "section": "Next steps", "from_user_note": False}]}),
    )
    res = client.post(f"/meetings/{meeting_id}/enhance", json={})
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == BotState.COMPLETED.value
    assert data["error_message"] == ""
    assert db.get_meeting(meeting_id).error_message == ""


def test_enhance_after_both_failed_keeps_summary_warning(isolated_db, monkeypatch, tmp_path):
    client, meeting_id = _signup_and_create_meeting("pp_enhance_both@example.com")
    m = _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id, fail_notes=True, fail_summary=True)
    assert m.error_message
    assert not m.summary_path

    monkeypatch.setattr(
        "app.api.notepad_routes._llm",
        lambda prompt: json.dumps({"lines": [{"text": "Action item", "section": "Next steps", "from_user_note": False}]}),
    )
    res = client.post(f"/meetings/{meeting_id}/enhance", json={})
    assert res.status_code == 200
    expected = "The summary could not be generated. Your transcript and notes are saved."
    assert res.json()["error_message"] == expected
    assert db.get_meeting(meeting_id).error_message == expected


def test_enhance_and_markdown_fallback_preserve_section(isolated_db, monkeypatch, tmp_path):
    client, meeting_id = _signup_and_create_meeting("pp_enhance_section@example.com")
    _run_post_processing_with_mocks(monkeypatch, tmp_path, meeting_id, fail_notes=False, fail_summary=False)

    monkeypatch.setattr(
        "app.api.notepad_routes._llm",
        lambda prompt: json.dumps({
            "lines": [
                {"text": "Agreed on Q3 scope", "section": "Decisions", "from_user_note": False},
                {"text": "Send deck to team", "section": "Next steps", "from_user_note": True},
            ]
        }),
    )
    res = client.post(f"/meetings/{meeting_id}/enhance", json={})
    assert res.status_code == 200

    lines_res = client.get(f"/meetings/{meeting_id}/lines")
    assert lines_res.status_code == 200
    stored_lines = lines_res.json()["lines"]
    assert [(ln["text"], ln["section"]) for ln in stored_lines] == [
        ("Agreed on Q3 scope", "Decisions"),
        ("Send deck to team", "Next steps"),
    ]

    # Remove stored enhanced_lines.json to verify the markdown fallback parser also preserves section headings.
    lines_file = settings.meetings_dir / meeting_id / "notes" / "enhanced_lines.json"
    lines_file.unlink()
    fallback_res = client.get(f"/meetings/{meeting_id}/lines")
    assert fallback_res.status_code == 200
    fallback_lines = fallback_res.json()["lines"]
    assert [(ln["text"], ln["section"]) for ln in fallback_lines] == [
        ("Agreed on Q3 scope", "Decisions"),
        ("Send deck to team", "Next steps"),
    ]


def test_extension_token_scoping_and_revoke(isolated_db, monkeypatch):
    login_client, _existing_id = _signup_and_create_meeting("ext_scope@example.com")

    token_res = login_client.post("/system/extension-token")
    assert token_res.status_code == 200
    ext_token = token_res.json()["token"]
    session_row = db.get_session(hash_session_token(ext_token))
    assert session_row is not None
    assert session_row["user_agent"] == "zorva-extension-upload"

    # Also seed an older "zorva-extension" token to verify it is restricted and revoked too.
    legacy_token = "legacy-ext-token-value"
    db.create_session(
        token_hash=hash_session_token(legacy_token),
        user_id=session_row["user_id"],
        expires_at=session_row["expires_at"],
        user_agent="zorva-extension",
    )

    monkeypatch.setattr("app.api.routes.run_post_processing", lambda *args, **kwargs: None)

    ext_client = TestClient(app)
    for tok in (ext_token, legacy_token):
        headers = {"Authorization": f"Bearer {tok}", "x-enforce-auth": "true"}

        # Allowed routes
        auth_res = ext_client.get("/system/auth-status", headers=headers)
        assert auth_res.status_code == 200
        assert auth_res.json()["is_signed_in"] is True

        create_res = ext_client.post(
            "/meetings",
            json={"meet_url": "https://meet.google.com/abc-defg-hij", "title": "Scoped"},
            headers=headers,
        )
        assert create_res.status_code == 201
        created_id = create_res.json()["id"]

        upload_res = ext_client.post(
            f"/meetings/{created_id}/upload-audio",
            content=b"x" * 5120,
            headers={**headers, "Content-Type": "audio/webm"},
        )
        assert upload_res.status_code == 202

        # Disallowed routes must return 401
        assert ext_client.get("/meetings", headers=headers).status_code == 401
        assert ext_client.get(f"/meetings/{created_id}", headers=headers).status_code == 401
        assert ext_client.get(f"/meetings/{created_id}/lines", headers=headers).status_code == 401
        assert ext_client.post("/system/extension-token", headers=headers).status_code == 401
        assert ext_client.post("/system/extension-token/revoke", headers=headers).status_code == 401

    # Revoke using the normal login session
    revoke_res = login_client.post("/system/extension-token/revoke")
    assert revoke_res.status_code == 200
    assert revoke_res.json()["revoked"] == 2

    # Extension tokens are now invalid, even on allowed routes
    for tok in (ext_token, legacy_token):
        headers = {"Authorization": f"Bearer {tok}", "x-enforce-auth": "true"}
        assert ext_client.get("/system/auth-status", headers=headers).json()["is_signed_in"] is False
        assert ext_client.post(
            "/meetings",
            json={"meet_url": "https://meet.google.com/abc-defg-hij", "title": "After revoke"},
            headers=headers,
        ).status_code == 401

    # Normal login session still works
    assert login_client.get("/system/auth-status").json()["is_signed_in"] is True
    assert login_client.get("/meetings").status_code == 200


def test_extension_token_returns_extension_ids(isolated_db, monkeypatch):
    login_client, _existing_id = _signup_and_create_meeting("ext_ids@example.com")
    monkeypatch.setattr(settings, "extension_ids", "ext-b, ext-a")
    res = login_client.post("/system/extension-token")
    assert res.status_code == 200
    data = res.json()
    assert data["extension_ids"] == ["ext-a", "ext-b"]


def test_meeting_source_computed_without_db_column(isolated_db, monkeypatch):
    client, bot_id = _signup_and_create_meeting("source_test@example.com")

    # Bot meeting with meet_url -> "BOT"
    assert client.get(f"/meetings/{bot_id}").json()["source"] == "BOT"

    # Scratch note without meet_url -> None (null)
    scratch_res = client.post("/meetings", json={"title": "Scratch"})
    assert scratch_res.status_code == 201
    scratch_id = scratch_res.json()["id"]
    assert scratch_res.json()["source"] is None
    assert client.get(f"/meetings/{scratch_id}").json()["source"] is None

    # Extension upload -> "EXTENSION", and survives deleting the audio file
    monkeypatch.setattr("app.api.routes.run_post_processing", lambda *args, **kwargs: None)
    up_create = client.post(
        "/meetings",
        json={"meet_url": "https://meet.google.com/abc-defg-hij", "title": "Ext upload"},
    )
    assert up_create.status_code == 201
    ext_id = up_create.json()["id"]

    up_res = client.post(
        f"/meetings/{ext_id}/upload-audio",
        content=b"x" * 5120,
        headers={"Content-Type": "audio/webm"},
    )
    assert up_res.status_code == 202

    fetched = client.get(f"/meetings/{ext_id}").json()
    assert fetched["source"] == "EXTENSION"

    # Delete audio file; source must still be EXTENSION
    Path(fetched["audio_path"]).unlink()
    assert client.get(f"/meetings/{ext_id}").json()["source"] == "EXTENSION"
    listed = {m["id"]: m["source"] for m in client.get("/meetings").json()}
    assert listed[ext_id] == "EXTENSION"
    assert listed[bot_id] == "BOT"
    assert listed[scratch_id] is None


