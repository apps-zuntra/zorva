"""Tests for Phase 4 Local Speech-to-Text (faster-whisper)."""
import json
import sys
import wave
import numpy as np
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.config import settings
from app.database import db, BotState
from app.audio.processor import AudioProcessor
from app.transcription.whisper_service import (
    WhisperService,
    WhisperServiceException,
    format_timestamp,
    whisper_service,
)
from app.meet.coordinator import MeetingCoordinator


@pytest.fixture
def temp_transcript_dir(tmp_path):
    t_dir = tmp_path / "transcript"
    t_dir.mkdir(parents=True, exist_ok=True)
    return t_dir


def create_synthetic_audio(file_path: Path, duration_s: float = 2.0, sample_rate: int = 16000) -> Path:
    """Helper to generate a clean 16kHz mono synthetic audio WAV file."""
    n_frames = int(duration_s * sample_rate)
    t = np.linspace(0, duration_s, n_frames, endpoint=False)
    tone = (np.sin(2 * np.pi * 440 * t) * 16384).astype(np.int16)

    file_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(file_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(tone.tobytes())

    return file_path


class TestWhisperFormatting:
    def test_format_timestamp(self):
        assert format_timestamp(0.0) == "00:00:00"
        assert format_timestamp(45.2) == "00:00:45"
        assert format_timestamp(65.0) == "00:01:05"
        assert format_timestamp(3665.0) == "01:01:05"
        assert format_timestamp(-5.0) == "00:00:00"

    def test_mock_transcription_structure(self, tmp_path):
        audio_file = tmp_path / "test.wav"
        create_synthetic_audio(audio_file, duration_s=4.0)

        service = WhisperService(force_mock=True)
        res = service.transcribe(audio_file)

        assert "text" in res
        assert "segments" in res
        assert "language" in res
        assert res["language"] == "en"
        assert len(res["segments"]) >= 1
        assert res["duration"] == 4.0

        for seg in res["segments"]:
            assert "start" in seg
            assert "end" in seg
            assert "text" in seg
            assert "timestamp" in seg

    def test_save_transcript_files(self, tmp_path):
        service = WhisperService(force_mock=True)
        sample_res = {
            "text": "[00:00:00] Hello world\n[00:00:05] Goodbye",
            "segments": [
                {"id": 0, "start": 0.0, "end": 5.0, "text": "Hello world", "timestamp": "[00:00:00 -> 00:00:05]"},
                {"id": 1, "start": 5.0, "end": 8.0, "text": "Goodbye", "timestamp": "[00:00:05 -> 00:00:08]"},
            ],
            "language": "en",
            "language_probability": 0.98,
            "duration": 8.0,
        }

        out_dir = tmp_path / "output_transcripts"
        txt_path, json_path = service.save_transcript_files(sample_res, out_dir)

        assert txt_path.exists()
        assert json_path.exists()
        assert "Hello world" in txt_path.read_text(encoding="utf-8")

        loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
        assert loaded_json["language"] == "en"
        assert len(loaded_json["segments"]) == 2

    def test_transcribe_nonexistent_file_raises(self, tmp_path):
        service = WhisperService(force_mock=True)
        with pytest.raises(WhisperServiceException):
            service.transcribe(tmp_path / "does_not_exist.wav")


class TestWhisperRealInference:
    def test_real_whisper_transcription(self, tmp_path):
        audio_file = tmp_path / "tone.wav"
        create_synthetic_audio(audio_file, duration_s=1.5)

        service = WhisperService(model_name="base", device="cpu", compute_type="int8")
        res = service.transcribe(audio_file)

        assert "text" in res
        assert "segments" in res
        assert "language" in res
        assert res["duration"] == pytest.approx(1.5, abs=0.1)


class TestCoordinatorTranscriptionIntegration:
    @pytest.mark.asyncio
    async def test_coordinator_lifecycle_through_transcription(self, tmp_path, monkeypatch):
        test_db_file = tmp_path / "test_transcribe.db"
        monkeypatch.setattr(db, "db_path", test_db_file)
        db.init_db()

        meeting = db.create_meeting("https://meet.google.com/abc-defg-hij")
        coord_mod = sys.modules["app.meet.coordinator"]
        coordinator = coord_mod.MeetingCoordinator()

        # Mock browser and joiner
        class MockBrowser:
            def __init__(self, headless=False):
                pass
            async def launch(self):
                return self
            async def get_or_create_page(self):
                return None
            async def close(self):
                pass

        class MockJoiner:
            def __init__(self, display_name=None):
                pass
            async def join(self, page, meet_url):
                pass

        class MockMonitor:
            def __init__(self, page):
                pass
            async def monitor_until_end(self):
                pass
            def request_stop(self):
                pass

        monkeypatch.setattr(coord_mod, "MeetBrowser", MockBrowser)
        monkeypatch.setattr(coord_mod, "MeetJoiner", MockJoiner)
        monkeypatch.setattr(coord_mod, "MeetMonitor", MockMonitor)

        # Force mock AudioCapture & mock WhisperService
        orig_audio_init = coord_mod.AudioCapture.__init__
        def mock_audio_init(self, output_path, device_index=None, force_mock=False):
            orig_audio_init(self, output_path=output_path, device_index=device_index, force_mock=True)

        monkeypatch.setattr(coord_mod.AudioCapture, "__init__", mock_audio_init)

        # Mock transcriber in app.processing
        mock_whisper = WhisperService(force_mock=True)
        orig_transcribe = mock_whisper.transcribe
        mock_whisper.transcribe = lambda path, **_kw: orig_transcribe(path)
        monkeypatch.setattr("app.processing.transcriber", mock_whisper)

        await coordinator.start_meeting(meeting.id, meeting.meet_url)
        session = coordinator._active_sessions.get(meeting.id)
        if session and session.get("task"):
            await session["task"]

        # Verify final meeting state and artifacts
        m = db.get_meeting(meeting.id)
        assert m.status == BotState.COMPLETED
        assert m.audio_path is not None
        assert m.transcript_txt_path is not None
        assert m.transcript_json_path is not None
        assert Path(m.transcript_txt_path).exists()
        assert Path(m.transcript_json_path).exists()

        # Verify API endpoint returns transcript
        client = TestClient(app)
        res = client.get(f"/meetings/{meeting.id}/transcript")
        assert res.status_code == 200
        data = res.json()
        assert data["available"] is True
        assert data["transcript"] is not None
        assert len(data["transcript"]) > 0
