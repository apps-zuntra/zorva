"""Tests for Phase 6 features: audio streaming, exports (md/json/zip), reprocessing, and system status."""
import io
import json
import zipfile
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.config import settings
from app.database import db, BotState


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def sample_meeting_with_artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
    test_db = tmp_path / "test_phase6.db"
    monkeypatch.setattr(db, "db_path", test_db)
    db.init_db()

    meeting = db.create_meeting(meet_url="https://meet.google.com/abc-defg-hij")
    
    # Create sample files
    meeting_dir = tmp_path / "data" / "meetings" / meeting.id
    audio_dir = meeting_dir / "audio"
    transcript_dir = meeting_dir / "transcript"
    notes_dir = meeting_dir / "notes"
    summary_dir = meeting_dir / "summary"

    audio_dir.mkdir(parents=True, exist_ok=True)
    transcript_dir.mkdir(parents=True, exist_ok=True)
    notes_dir.mkdir(parents=True, exist_ok=True)
    summary_dir.mkdir(parents=True, exist_ok=True)

    audio_file = audio_dir / "meeting.wav"
    audio_file.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00")

    txt_file = transcript_dir / "transcript.txt"
    txt_file.write_text("[00:00:01] Hello team, welcome to the kickoff.", encoding="utf-8")

    json_file = transcript_dir / "transcript.json"
    json_file.write_text(json.dumps({"text": "Hello team, welcome to the kickoff.", "duration": 5.0}), encoding="utf-8")

    notes_file = notes_dir / "notes.md"
    notes_file.write_text("## Meeting Notes\n- Project kickoff discussion.\n", encoding="utf-8")

    summary_file = summary_dir / "summary.md"
    summary_file.write_text("## Executive Meeting Summary\nTeam kicked off the project.\n", encoding="utf-8")

    db.update_artifacts(
        meeting.id,
        audio_path=str(audio_file),
        transcript_txt_path=str(txt_file),
        transcript_json_path=str(json_file),
        notes_path=str(notes_file),
        summary_path=str(summary_file),
    )
    db.update_status(meeting.id, BotState.COMPLETED)

    return db.get_meeting(meeting.id)


class TestAudioPlaybackEndpoint:
    def test_get_meeting_audio_success(self, client, sample_meeting_with_artifacts):
        res = client.get(f"/meetings/{sample_meeting_with_artifacts.id}/audio")
        assert res.status_code == 200
        assert res.headers["content-type"] == "audio/wav"
        assert len(res.content) > 0

    def test_get_meeting_audio_not_found(self, client):
        res = client.get("/meetings/nonexistent-id/audio")
        assert res.status_code == 404


class TestExportEndpoints:
    def test_export_markdown(self, client, sample_meeting_with_artifacts):
        res = client.get(f"/meetings/{sample_meeting_with_artifacts.id}/export?format=markdown")
        assert res.status_code == 200
        assert "text/markdown" in res.headers["content-type"]
        assert f"attachment; filename=\"meeting_{sample_meeting_with_artifacts.id}.md\"" in res.headers["content-disposition"]
        text = res.text
        assert "Meeting Report" in text
        assert "Project kickoff discussion" in text
        assert "Hello team, welcome to the kickoff." in text

    def test_export_json(self, client, sample_meeting_with_artifacts):
        res = client.get(f"/meetings/{sample_meeting_with_artifacts.id}/export?format=json")
        assert res.status_code == 200
        assert "application/json" in res.headers["content-type"]
        data = res.json()
        assert data["meeting_id"] == sample_meeting_with_artifacts.id
        assert "Project kickoff discussion" in data["notes"]
        assert "Hello team" in data["transcript_text"]
        assert data["transcript_details"]["duration"] == 5.0

    def test_export_zip(self, client, sample_meeting_with_artifacts):
        res = client.get(f"/meetings/{sample_meeting_with_artifacts.id}/export?format=zip")
        assert res.status_code == 200
        assert "application/zip" in res.headers["content-type"]
        
        # Verify zip archive contents
        zip_buf = io.BytesIO(res.content)
        with zipfile.ZipFile(zip_buf, "r") as zf:
            file_list = zf.namelist()
            assert "README.md" in file_list
            assert "audio/meeting.wav" in file_list
            assert "transcript/transcript.txt" in file_list
            assert "transcript/transcript.json" in file_list
            assert "notes/notes.md" in file_list
            assert "summary/summary.md" in file_list

    def test_export_invalid_format(self, client, sample_meeting_with_artifacts):
        res = client.get(f"/meetings/{sample_meeting_with_artifacts.id}/export?format=pdf")
        assert res.status_code == 422

    def test_export_not_found(self, client):
        res = client.get("/meetings/nonexistent-id/export?format=markdown")
        assert res.status_code == 404


class TestReprocessEndpoint:
    def test_reprocess_meeting_action(self, client, sample_meeting_with_artifacts, monkeypatch):
        # Mock Ollama service
        from app.summarization.ollama_service import OllamaService
        mock_ollama = OllamaService(force_mock=True)
        import app.api.routes as routes_mod
        monkeypatch.setattr(routes_mod, "ollama_service", mock_ollama)

        res = client.post(f"/meetings/{sample_meeting_with_artifacts.id}/reprocess?action=all")
        assert res.status_code == 200
        data = res.json()
        assert data["id"] == sample_meeting_with_artifacts.id
        assert Path(data["notes_path"]).exists()
        assert Path(data["summary_path"]).exists()

    def test_reprocess_not_found(self, client):
        res = client.post("/meetings/nonexistent-id/reprocess?action=all")
        assert res.status_code == 404


class TestSystemDiagnosticsEndpoint:
    def test_system_status(self, client):
        res = client.get("/system/status")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "ok"
        assert "ollama" in data
        assert "whisper" in data
        assert "audio" in data
        assert "online" in data["ollama"]
        assert "model" in data["whisper"]
