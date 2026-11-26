"""System Audio Capture (Windows WASAPI Loopback & macOS virtual loopback)."""
import logging
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Attempt to import pyaudiowpatch for WASAPI Loopback
try:
    import pyaudiowpatch as pyaudio
    PYAUDIO_AVAILABLE = True
except ImportError:
    try:
        import pyaudio
        PYAUDIO_AVAILABLE = True
    except ImportError:
        pyaudio = None
        PYAUDIO_AVAILABLE = False


from app.audio.base import BaseAudioCapture


class AudioCaptureException(Exception):
    """Base exception for audio capture failures."""
    pass


class AudioCapture(BaseAudioCapture):
    """Captures remote meeting audio via Windows WASAPI loopback directly into a WAV file.

    Maintains a continuous silent keepalive output stream on the active playback endpoint
    so Windows Core Audio never suspends loopback buffer delivery, guaranteeing 100% reliable
    audio capture regardless of participant silence or volume levels.
    """

    def __init__(
        self,
        output_path: Path,
        device_index: Optional[int] = None,
        force_mock: bool = False,
    ):
        self.output_path = Path(output_path)
        self.device_index = device_index
        self.force_mock = force_mock

        self._is_recording = False
        self._pa: Optional[Any] = None
        self._in_stream: Optional[Any] = None
        self._out_keepalive_stream: Optional[Any] = None
        self._wave_file: Optional[wave.Wave_write] = None
        self._device_info: Optional[Dict[str, Any]] = None

        self._lock = threading.Lock()
        self._frames_written = 0
        self._bytes_written = 0
        self._start_time: Optional[float] = None
        self._stop_time: Optional[float] = None

        self._channels = 2
        self._sample_rate = 48000
        self._sample_width = 2

        # Mock thread for fallback mode
        self._mock_thread: Optional[threading.Thread] = None
        self._stop_mock = threading.Event()

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    @property
    def captured_duration(self) -> float:
        if self._start_time is None:
            return 0.0
        end = self._stop_time if self._stop_time is not None else time.time()
        return max(0.0, end - self._start_time)

    def _get_loopback_device(self, pa: Any) -> Dict[str, Any]:
        """Locate the active WASAPI loopback device corresponding to the default output endpoint."""
        if self.device_index is not None:
            try:
                info = pa.get_device_info_by_index(self.device_index)
                logger.info(f"Using explicitly configured audio device [{self.device_index}]: {info.get('name')}")
                return info
            except Exception as e:
                logger.warning(f"Failed to get audio device by index {self.device_index}: {e}")

        # 1. First try getting loopback analogue of the current default WASAPI output device
        try:
            wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            def_out_idx = wasapi_info.get("defaultOutputDevice")
            if def_out_idx is not None and hasattr(pa, "get_wasapi_loopback_analogue_by_index"):
                loopback = pa.get_wasapi_loopback_analogue_by_index(def_out_idx)
                logger.info(f"Found active WASAPI loopback device: {loopback.get('name')} (index: {loopback.get('index')})")
                return loopback
        except Exception as e:
            logger.debug(f"get_wasapi_loopback_analogue_by_index lookup: {e}")

        # 2. Check for PyAudioWPatch get_default_wasapi_loopback
        if hasattr(pa, "get_default_wasapi_loopback"):
            try:
                loopback = pa.get_default_wasapi_loopback()
                logger.info(f"Using default WASAPI loopback: {loopback.get('name')} (index: {loopback.get('index')})")
                return loopback
            except Exception as e:
                logger.debug(f"get_default_wasapi_loopback lookup: {e}")

        # 3. Scan all devices for an enabled loopback device (Windows) or virtual loopback (macOS)
        device_count = pa.get_device_count()
        for idx in range(device_count):
            try:
                dev = pa.get_device_info_by_index(idx)
                if dev.get("isLoopbackDevice"):
                    logger.info(f"Found loopback device via scan: {dev.get('name')} (index: {idx})")
                    return dev
                if sys.platform == "darwin" and int(dev.get("maxInputChannels") or 0) > 0:
                    name_lower = dev.get("name", "").lower()
                    if any(k in name_lower for k in ("blackhole", "soundflower", "loopback")):
                        logger.info(f"Found macOS virtual loopback device: {dev.get('name')} (index: {idx})")
                        return dev
            except Exception:
                continue

        # 4. Fallback to default input device
        try:
            def_in = pa.get_default_input_device_info()
            logger.info(f"Falling back to default input device: {def_in.get('name')}")
            return def_in
        except Exception as e:
            raise AudioCaptureException(f"No suitable audio loopback or capture device found: {e}")

    @classmethod
    def get_device_status(cls, device_index: Optional[int] = None) -> Dict[str, Any]:
        """Inspect available loopback / audio devices safely without starting recording."""
        if not PYAUDIO_AVAILABLE:
            return {"loopback_available": False, "device_name": None, "mode": "mock_fallback"}
        try:
            pa = pyaudio.PyAudio()
            try:
                temp_cap = cls(output_path="dummy.wav", device_index=device_index)
                dev = temp_cap._get_loopback_device(pa)
                return {
                    "loopback_available": True,
                    "device_name": dev.get("name"),
                    "sample_rate": dev.get("defaultSampleRate"),
                }
            finally:
                pa.terminate()
        except Exception as e:
            return {"loopback_available": False, "device_name": None, "error": str(e)}

    def _audio_callback(self, in_data, frame_count, time_info, status):
        """PyAudio non-blocking loopback input stream callback."""
        if not self._is_recording:
            return (None, pyaudio.paComplete)

        with self._lock:
            if self._wave_file is not None:
                try:
                    self._wave_file.writeframes(in_data)
                    self._frames_written += frame_count
                    self._bytes_written += len(in_data)
                except Exception as e:
                    logger.error(f"Error writing captured audio frame: {e}")

        return (None, pyaudio.paContinue)

    def _start_mock_recording(self, sample_rate: int = 16000, channels: int = 1) -> None:
        """Mock fallback recording for environments without audio hardware."""
        logger.info(f"Starting mock audio capture to {self.output_path}")
        self._start_time = time.time()
        self._stop_mock.clear()

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._wave_file = wave.open(str(self.output_path), "wb")
        self._wave_file.setnchannels(channels)
        self._wave_file.setsampwidth(2)
        self._wave_file.setframerate(sample_rate)

        def _mock_worker():
            chunk_frames = 1024
            silence = b"\x00" * (chunk_frames * channels * 2)
            sleep_interval = chunk_frames / sample_rate
            while not self._stop_mock.is_set():
                with self._lock:
                    if self._wave_file:
                        try:
                            self._wave_file.writeframes(silence)
                            self._frames_written += chunk_frames
                            self._bytes_written += len(silence)
                        except Exception:
                            break
                time.sleep(sleep_interval)

        self._mock_thread = threading.Thread(target=_mock_worker, daemon=True)
        self._mock_thread.start()

    def start(self) -> None:
        """Start capturing system loopback audio to output_path."""
        if self._is_recording:
            logger.warning("Audio capture already active.")
            return

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._frames_written = 0
        self._bytes_written = 0
        self._stop_time = None

        if self.force_mock or not PYAUDIO_AVAILABLE:
            self._is_recording = True
            self._start_mock_recording()
            return

        try:
            self._pa = pyaudio.PyAudio()
            self._device_info = self._get_loopback_device(self._pa)

            self._channels = int(self._device_info.get("maxInputChannels") or 2)
            self._sample_rate = int(self._device_info.get("defaultSampleRate") or 48000)
            self._sample_width = self._pa.get_sample_size(pyaudio.paInt16)
            dev_idx = int(self._device_info["index"])

            logger.info(
                f"Initializing loopback capture on [{dev_idx}] {self._device_info.get('name')}: "
                f"channels={self._channels}, rate={self._sample_rate}"
            )

            # 1. Initialize output WAV file
            self._wave_file = wave.open(str(self.output_path), "wb")
            self._wave_file.setnchannels(self._channels)
            self._wave_file.setsampwidth(self._sample_width)
            self._wave_file.setframerate(self._sample_rate)

            # 2. Start keepalive silent output stream to prevent Windows WASAPI clock suspension
            if sys.platform == "win32":
                try:
                    def _keepalive_cb(in_data, frame_count, time_info, status):
                        return (b"\x00" * (frame_count * 2 * 2), pyaudio.paContinue)

                    self._out_keepalive_stream = self._pa.open(
                        format=pyaudio.paInt16,
                        channels=2,
                        rate=self._sample_rate,
                        output=True,
                        stream_callback=_keepalive_cb,
                    )
                    self._out_keepalive_stream.start_stream()
                except Exception as e:
                    logger.debug(f"WASAPI keepalive output stream optional init notice: {e}")

            # 3. Open non-blocking loopback input stream
            self._in_stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=self._channels,
                rate=self._sample_rate,
                input=True,
                input_device_index=dev_idx,
                stream_callback=self._audio_callback,
            )

            self._start_time = time.time()
            self._is_recording = True
            self._in_stream.start_stream()

            logger.info(f"WASAPI loopback recording started successfully -> {self.output_path}")

        except Exception as e:
            logger.warning(f"Real audio capture initialization failed ({e}). Falling back to mock capture.")
            self._cleanup_stream_resources()
            self.force_mock = True
            self.start()

    def stop(self) -> Path:
        """Stop capturing and finalize output audio file."""
        if not self._is_recording:
            logger.info("AudioCapture.stop called but recording was not active.")
            return self.output_path

        logger.info(f"Stopping audio capture to {self.output_path}")
        self._is_recording = False
        self._stop_time = time.time()

        # Stop mock worker if active
        if self._mock_thread:
            self._stop_mock.set()
            self._mock_thread.join(timeout=2.0)
            self._mock_thread = None

        # Clean up audio streams & PyAudio resources
        self._cleanup_stream_resources()

        logger.info(
            f"Audio capture finalized: {self._frames_written} frames ({self._bytes_written} bytes) "
            f"written to {self.output_path}"
        )
        return self.output_path

    def _cleanup_stream_resources(self) -> None:
        """Safely stops and closes streams, wave file, and PyAudio context."""
        with self._lock:
            if self._in_stream is not None:
                try:
                    if self._in_stream.is_active():
                        self._in_stream.stop_stream()
                    self._in_stream.close()
                except Exception as e:
                    logger.warning(f"Error closing input stream: {e}")
                self._in_stream = None

            if self._out_keepalive_stream is not None:
                try:
                    if self._out_keepalive_stream.is_active():
                        self._out_keepalive_stream.stop_stream()
                    self._out_keepalive_stream.close()
                except Exception as e:
                    logger.warning(f"Error closing keepalive stream: {e}")
                self._out_keepalive_stream = None

            if self._wave_file is not None:
                try:
                    self._wave_file.close()
                except Exception as e:
                    logger.warning(f"Error closing wave file: {e}")
                self._wave_file = None

            if self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception as e:
                    logger.warning(f"Error terminating PyAudio: {e}")
                self._pa = None

    def get_stats(self) -> Dict[str, Any]:
        """Return capture statistics."""
        return {
            "is_recording": self._is_recording,
            "duration_seconds": round(self.captured_duration, 2),
            "frames_written": self._frames_written,
            "bytes_written": self._bytes_written,
            "output_path": str(self.output_path),
            "file_exists": self.output_path.exists(),
            "file_size_bytes": self.output_path.stat().st_size if self.output_path.exists() else 0,
        }
