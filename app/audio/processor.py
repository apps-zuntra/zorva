"""Audio preprocessing, format validation, and Whisper preparation."""
import logging
import math
import struct
import wave
from pathlib import Path
from typing import Dict, Any, Optional

import numpy as np
import scipy.signal

logger = logging.getLogger(__name__)


class AudioProcessorException(Exception):
    """Exception raised during audio processing or conversion."""
    pass


class AudioProcessor:
    """Prepares, validates, and converts recorded audio files for Whisper transcription."""

    @staticmethod
    def validate_audio(file_path: Path) -> Dict[str, Any]:
        """Validate WAV audio file integrity, duration, and energy levels.

        Returns a detailed dictionary describing audio metadata and validity.
        """
        path = Path(file_path)
        if not path.exists():
            return {
                "is_valid": False,
                "error": f"Audio file not found: {path}",
                "duration_seconds": 0.0,
                "file_size_bytes": 0,
            }

        size = path.stat().st_size
        if size < 44:  # Minimum valid WAV header size
            return {
                "is_valid": False,
                "error": f"Audio file too small ({size} bytes), incomplete WAV header",
                "duration_seconds": 0.0,
                "file_size_bytes": size,
            }

        try:
            with wave.open(str(path), "rb") as wf:
                channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                frame_rate = wf.getframerate()
                n_frames = wf.getnframes()
                duration = n_frames / float(frame_rate) if frame_rate > 0 else 0.0

                # Read sample frames to calculate RMS energy level
                raw_data = wf.readframes(min(n_frames, 48000 * 5))  # Sample first 5s
                rms_energy = 0.0
                if raw_data and sample_width == 2:
                    # Parse 16-bit signed PCM
                    count = len(raw_data) // 2
                    shorts = struct.unpack(f"<{count}h", raw_data)
                    sum_sq = sum(s * s for s in shorts)
                    rms_energy = math.sqrt(sum_sq / count) if count > 0 else 0.0

                is_valid = n_frames > 0 and duration > 0.0

                return {
                    "is_valid": is_valid,
                    "error": None if is_valid else "WAV contains zero frames",
                    "channels": channels,
                    "sample_width": sample_width,
                    "sample_rate": frame_rate,
                    "frames": n_frames,
                    "duration_seconds": round(duration, 3),
                    "file_size_bytes": size,
                    "rms_energy": round(rms_energy, 2),
                }

        except wave.Error as e:
            logger.warning(f"Corrupt or invalid WAV header in {path}: {e}")
            return {
                "is_valid": False,
                "error": f"Invalid WAV file format: {e}",
                "duration_seconds": 0.0,
                "file_size_bytes": size,
            }
        except Exception as e:
            logger.warning(f"Failed to inspect audio file {path}: {e}")
            return {
                "is_valid": False,
                "error": str(e),
                "duration_seconds": 0.0,
                "file_size_bytes": size,
            }

    @staticmethod
    def convert_for_whisper(
        input_path: Path,
        output_path: Optional[Path] = None,
        target_sr: int = 16000,
    ) -> Path:
        """Converts any PCM WAV audio file to 16kHz Mono 16-bit PCM WAV.

        This ensures 100% compatibility and optimal performance for faster-whisper.
        """
        in_p = Path(input_path)
        if not in_p.exists():
            raise AudioProcessorException(f"Input file not found: {in_p}")

        if output_path is None:
            output_path = in_p.parent / f"{in_p.stem}_16k.wav"
        else:
            output_path = Path(output_path)

        output_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            with wave.open(str(in_p), "rb") as wf:
                channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                orig_sr = wf.getframerate()
                n_frames = wf.getnframes()

                if sample_width != 2:
                    raise AudioProcessorException(f"Unsupported sample width: {sample_width} (expected 16-bit PCM)")

                raw_bytes = wf.readframes(n_frames)

            if not raw_bytes:
                # Create empty valid 16kHz mono WAV file
                with wave.open(str(output_path), "wb") as out_wf:
                    out_wf.setnchannels(1)
                    out_wf.setsampwidth(2)
                    out_wf.setframerate(target_sr)
                return output_path

            # Load int16 array
            audio_data = np.frombuffer(raw_bytes, dtype=np.int16)

            # Reshape into [frames, channels]
            if channels > 1:
                audio_data = audio_data.reshape(-1, channels)
                # Downmix to mono by averaging channels
                mono_data = audio_data.mean(axis=1).astype(np.int16)
            else:
                mono_data = audio_data

            # Remove DC offset
            mono_float = mono_data.astype(np.float32)
            if len(mono_float) > 0:
                mono_float -= np.mean(mono_float)

            # Resample if sample rate differs
            if orig_sr != target_sr and len(mono_float) > 0:
                logger.info(f"Resampling audio from {orig_sr} Hz to {target_sr} Hz")
                gcd = math.gcd(orig_sr, target_sr)
                up = target_sr // gcd
                down = orig_sr // gcd
                mono_float = scipy.signal.resample_poly(mono_float, up, down)

            # Smart peak & RMS volume normalization for optimal speech clarity
            if len(mono_float) > 0:
                max_val = np.max(np.abs(mono_float))
                if max_val > 50:  # If audio has audible signal
                    target_peak = 28000.0
                    gain = min(target_peak / max_val, 8.0)  # Max +18dB gain limit to prevent noise amplification
                    mono_float = mono_float * gain

            final_data = np.clip(mono_float, -32768, 32767).astype(np.int16)

            # Write out converted 16kHz Mono WAV
            with wave.open(str(output_path), "wb") as out_wf:
                out_wf.setnchannels(1)
                out_wf.setsampwidth(2)
                out_wf.setframerate(target_sr)
                out_wf.writeframes(final_data.tobytes())

            logger.info(
                f"Successfully converted audio for Whisper: {output_path} "
                f"({len(final_data) / target_sr:.2f}s, 1 channel @ {target_sr} Hz)"
            )
            return output_path

        except Exception as e:
            logger.error(f"Failed to convert audio for Whisper: {e}")
            raise AudioProcessorException(f"Audio conversion failed: {e}") from e

    @staticmethod
    def convert_to_wav_mono_16k(input_path: Path, output_path: Optional[Path] = None) -> Path:
        """Convert any audio file (webm/opus, ogg, m4a) to 16 kHz mono WAV with ffmpeg."""
        import shutil
        import subprocess
        in_p = Path(input_path)
        out_p = Path(output_path) if output_path else in_p.parent / f"{in_p.stem}_16k.wav"
        if shutil.which("ffmpeg") is None:
            raise AudioProcessorException("ffmpeg is not installed or not on PATH.")
        cmd = ["ffmpeg", "-y", "-i", str(in_p), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_p)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if r.returncode != 0 or not out_p.exists():
            raise AudioProcessorException(f"ffmpeg failed: {r.stderr[-300:]}")
        return out_p
