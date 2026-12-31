"""Tests for Phase 3 Audio Capture and Processing."""
import time
import wave
import struct
import numpy as np
import pytest
from pathlib import Path

from app.audio.capture import AudioCapture, AudioCaptureException
from app.audio.processor import AudioProcessor, AudioProcessorException
from app.meet.coordinator import MeetingCoordinator
from app.database import db, BotState


@pytest.fixture
def temp_audio_dir(tmp_path):
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    return audio_dir


def create_synthetic_wav(
    file_path: Path,
    duration_s: float = 1.0,
    sample_rate: int = 48000,
    channels: int = 2,
    frequency: float = 440.0,
) -> Path:
    """Helper to generate a valid synthetic WAV file with a sine wave."""
    n_frames = int(duration_s * sample_rate)
    t = np.linspace(0, duration_s, n_frames, endpoint=False)
    # Sine tone with amplitude
    tone = (np.sin(2 * np.pi * frequency * t) * 16384).astype(np.int16)

    if channels > 1:
        stereo = np.column_stack([tone, tone])
        raw_bytes = stereo.tobytes()
    else:
        raw_bytes = tone.tobytes()

    file_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(file_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(raw_bytes)

    return file_path


class TestAudioCapture:
    def test_mock_audio_capture_lifecycle(self, temp_audio_dir):
        out_file = temp_audio_dir / "test_capture.wav"
        capture = AudioCapture(output_path=out_file, force_mock=True)

        assert not capture.is_recording
        assert capture.captured_duration == 0.0

        capture.start()
        assert capture.is_recording
        time.sleep(0.3)

        stats = capture.get_stats()
        assert stats["is_recording"] is True
        assert stats["frames_written"] > 0
        assert stats["bytes_written"] > 0

        saved = capture.stop()
        assert not capture.is_recording
        assert saved == out_file
        assert out_file.exists()
        assert out_file.stat().st_size > 44

    def test_audio_capture_double_start_and_stop(self, temp_audio_dir):
        out_file = temp_audio_dir / "double_test.wav"
        capture = AudioCapture(output_path=out_file, force_mock=True)

        capture.start()
        capture.start()  # Should handle safely
        time.sleep(0.1)
        capture.stop()
        capture.stop()  # Should handle safely
        assert out_file.exists()


class TestAudioProcessor:
    def test_validate_nonexistent_file(self, tmp_path):
        val = AudioProcessor.validate_audio(tmp_path / "does_not_exist.wav")
        assert val["is_valid"] is False
        assert "not found" in val["error"].lower()

    def test_validate_empty_file(self, tmp_path):
        empty_file = tmp_path / "empty.wav"
        empty_file.write_bytes(b"")
        val = AudioProcessor.validate_audio(empty_file)
        assert val["is_valid"] is False
        assert "too small" in val["error"].lower()

    def test_validate_corrupt_wav_file(self, tmp_path):
        corrupt = tmp_path / "corrupt.wav"
        corrupt.write_bytes(b"RIFF" + b"\x00" * 50)
        val = AudioProcessor.validate_audio(corrupt)
        assert val["is_valid"] is False
        assert val["error"] is not None

    def test_validate_valid_synthetic_wav(self, temp_audio_dir):
        wav_file = temp_audio_dir / "valid_tone.wav"
        create_synthetic_wav(wav_file, duration_s=1.5, sample_rate=48000, channels=2)

        val = AudioProcessor.validate_audio(wav_file)
        assert val["is_valid"] is True
        assert val["error"] is None
        assert val["channels"] == 2
        assert val["sample_rate"] == 48000
        assert val["duration_seconds"] == pytest.approx(1.5, abs=0.05)
        assert val["rms_energy"] > 5000  # Sine tone has clear energy

    def test_convert_for_whisper_resampling_and_mono(self, temp_audio_dir):
        # 48kHz Stereo audio
        orig_file = temp_audio_dir / "stereo_48k.wav"
        create_synthetic_wav(orig_file, duration_s=1.0, sample_rate=48000, channels=2)

        out_file = temp_audio_dir / "mono_16k.wav"
        converted_path = AudioProcessor.convert_for_whisper(
            input_path=orig_file,
            output_path=out_file,
            target_sr=16000,
        )

        assert converted_path == out_file
        assert out_file.exists()

        val = AudioProcessor.validate_audio(out_file)
        assert val["is_valid"] is True
        assert val["channels"] == 1  # Converted to Mono
        assert val["sample_rate"] == 16000  # Resampled to 16kHz
        assert val["duration_seconds"] == pytest.approx(1.0, abs=0.05)
        assert val["rms_energy"] > 5000

    def test_convert_for_whisper_nonexistent_raises(self, tmp_path):
        with pytest.raises(AudioProcessorException):
            AudioProcessor.convert_for_whisper(tmp_path / "nonexistent.wav")


import sys
from app.meet.coordinator import MeetingCoordinator

class TestCoordinatorAudioIntegration:
    @pytest.mark.asyncio
    async def test_coordinator_lifecycle_with_audio_mock(self, tmp_path, monkeypatch):
        coord_mod = sys.modules["app.meet.coordinator"]
        # Initialize test DB
        test_db_file = tmp_path / "test_meetings.db"
        monkeypatch.setattr(db, "db_path", test_db_file)
        db.init_db()

        meeting = db.create_meeting("https://meet.google.com/abc-defg-hij")
        coordinator = MeetingCoordinator()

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
                # Simulate short call
                pass
            def request_stop(self):
                pass

        monkeypatch.setattr(coord_mod, "MeetBrowser", MockBrowser)
        monkeypatch.setattr(coord_mod, "MeetJoiner", MockJoiner)
        monkeypatch.setattr(coord_mod, "MeetMonitor", MockMonitor)

        # Force mock AudioCapture
        orig_init = AudioCapture.__init__
        def mock_audio_init(self, output_path, device_index=None, force_mock=False):
            orig_init(self, output_path=output_path, device_index=device_index, force_mock=True)

        monkeypatch.setattr(coord_mod.AudioCapture, "__init__", mock_audio_init)

        await coordinator.start_meeting(meeting.id, meeting.meet_url)
        # Wait for task completion
        session = coordinator._active_sessions.get(meeting.id)
        if session and session.get("task"):
            await session["task"]

        # Check DB status (silent mock audio produces an empty transcript, which now ends in ERROR)
        m = db.get_meeting(meeting.id)
        assert m.status == BotState.ERROR
        assert m.audio_path is not None
        assert Path(m.audio_path).exists()
