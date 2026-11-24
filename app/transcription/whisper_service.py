"""Faster-whisper local speech-to-text service."""
import json
import logging
import threading
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from app.config import settings
from app.audio.processor import AudioProcessor

logger = logging.getLogger(__name__)

# Check if faster_whisper is available
try:
    from faster_whisper import WhisperModel
    import ctranslate2
    FASTER_WHISPER_AVAILABLE = True
except ImportError:
    WhisperModel = None
    ctranslate2 = None
    FASTER_WHISPER_AVAILABLE = False


class WhisperServiceException(Exception):
    """Exception raised for transcription errors."""
    pass


def format_timestamp(seconds: float) -> str:
    """Format seconds into HH:MM:SS string."""
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class WhisperService:
    """Handles local transcription using faster-whisper with model caching."""

    _cached_model: Optional[Any] = None
    _cached_model_key: Optional[str] = None
    _lock = threading.Lock()

    def __init__(
        self,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
        compute_type: Optional[str] = None,
        force_mock: bool = False,
    ):
        self.model_name = model_name or settings.whisper_model
        self.device = device or settings.whisper_device
        self.compute_type = compute_type or settings.whisper_compute_type
        self.force_mock = force_mock

    def _resolve_device_and_compute(self) -> Tuple[str, str]:
        """Auto-detect CUDA or fallback to CPU with optimal compute type."""
        device = self.device.lower()
        if device == "auto":
            has_cuda = False
            if ctranslate2 is not None:
                try:
                    has_cuda = ctranslate2.get_cuda_device_count() > 0
                except Exception:
                    has_cuda = False
            device = "cuda" if has_cuda else "cpu"

        compute_type = self.compute_type
        if compute_type == "default":
            compute_type = "float16" if device == "cuda" else "int8"

        return device, compute_type

    def get_model(self) -> Any:
        """Loads and returns the cached Whisper model singleton."""
        if self.force_mock or not FASTER_WHISPER_AVAILABLE:
            return None

        device, compute_type = self._resolve_device_and_compute()
        model_key = f"{self.model_name}_{device}_{compute_type}"

        with self._lock:
            if WhisperService._cached_model is not None and WhisperService._cached_model_key == model_key:
                return WhisperService._cached_model

            logger.info(
                f"Loading local Whisper model '{self.model_name}' on device='{device}', "
                f"compute_type='{compute_type}'..."
            )
            download_root = settings.whisper_model_dir
            model = WhisperModel(
                self.model_name,
                device=device,
                compute_type=compute_type,
                download_root=download_root,
            )
            WhisperService._cached_model = model
            WhisperService._cached_model_key = model_key
            logger.info("Local Whisper model loaded successfully.")
            return model

    def transcribe(
        self,
        audio_path: Path,
        language: Optional[str] = None,
        beam_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Transcribe an audio file into timestamped formatted text and structured JSON segments.

        Returns:
            {
                "text": full formatted transcript string with timestamps,
                "segments": list of segment dicts with start, end, timestamp, text,
                "language": detected language code,
                "language_probability": probability score,
                "duration": total duration in seconds,
            }
        """
        in_path = Path(audio_path)
        if not in_path.exists():
            raise WhisperServiceException(f"Audio file not found: {in_path}")

        # Ensure audio is 16kHz mono for optimal Whisper transcription
        val = AudioProcessor.validate_audio(in_path)
        if not val.get("is_valid") or val.get("duration_seconds", 0) <= 0:
            logger.warning(f"Audio file {in_path} is empty or invalid ({val.get('error')})")
            return {
                "text": "[00:00:00] (No speech recorded)",
                "segments": [],
                "language": "en",
                "language_probability": 1.0,
                "duration": 0.0,
            }

        # Convert to 16kHz mono if not already in that format
        if val.get("channels") != 1 or val.get("sample_rate") != 16000:
            target_16k = in_path.parent / f"{in_path.stem}_16k.wav"
            transcribe_path = AudioProcessor.convert_for_whisper(in_path, target_16k)
        else:
            transcribe_path = in_path

        # Handle mock mode
        if self.force_mock or not FASTER_WHISPER_AVAILABLE:
            logger.info("Using mock transcription mode.")
            duration = val.get("duration_seconds", 5.0)
            mock_segments = [
                {
                    "id": 0,
                    "start": 0.0,
                    "end": round(min(duration, 3.0), 2),
                    "timestamp": f"[{format_timestamp(0.0)} -> {format_timestamp(min(duration, 3.0))}]",
                    "text": "Welcome to the meeting. Let's discuss the project milestones.",
                    "avg_logprob": -0.15,
                    "no_speech_prob": 0.01,
                },
                {
                    "id": 1,
                    "start": round(min(duration, 3.0), 2),
                    "end": round(duration, 2),
                    "timestamp": f"[{format_timestamp(min(duration, 3.0))} -> {format_timestamp(duration)}]",
                    "text": "All action items will be tracked in our dashboard.",
                    "avg_logprob": -0.12,
                    "no_speech_prob": 0.02,
                },
            ]
            formatted_text = "\n".join(
                f"[{format_timestamp(s['start'])}] {s['text']}" for s in mock_segments
            )
            return {
                "text": formatted_text,
                "segments": mock_segments,
                "language": "en",
                "language_probability": 0.99,
                "duration": duration,
            }

        try:
            model = self.get_model()
            lang = language or settings.whisper_language
            b_size = beam_size or settings.whisper_beam_size

            initial_prompt = (
                "Meeting transcription with clear speech, proper punctuation, accurate names, "
                "and technical terminology. Do not repeat phrases or hallucinate."
            )

            logger.info(f"Starting faster-whisper inference on {transcribe_path} (beam_size={b_size}, lang={lang})...")
            segments_gen, info = model.transcribe(
                str(transcribe_path),
                language=lang,
                beam_size=b_size,
                best_of=5,
                patience=1.0,
                temperature=[0.0, 0.2, 0.4, 0.6],
                compression_ratio_threshold=2.4,
                log_prob_threshold=-1.0,
                no_speech_threshold=0.6,
                condition_on_previous_text=False,
                initial_prompt=initial_prompt,
                repetition_penalty=1.1,
                no_repeat_ngram_size=3,
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=400,
                    speech_pad_ms=300,
                    threshold=0.35,
                ),
            )

            segments = []
            text_lines = []

            for idx, s in enumerate(segments_gen):
                clean_text = s.text.strip()
                if not clean_text:
                    continue

                ts_str = f"[{format_timestamp(s.start)} -> {format_timestamp(s.end)}]"
                segments.append({
                    "id": idx,
                    "start": round(s.start, 2),
                    "end": round(s.end, 2),
                    "timestamp": ts_str,
                    "text": clean_text,
                    "avg_logprob": round(s.avg_logprob, 3) if hasattr(s, "avg_logprob") else 0.0,
                    "no_speech_prob": round(s.no_speech_prob, 3) if hasattr(s, "no_speech_prob") else 0.0,
                })
                text_lines.append(f"[{format_timestamp(s.start)}] {clean_text}")

            full_text = "\n".join(text_lines) if text_lines else "[00:00:00] (No speech detected in audio)"

            logger.info(
                f"Transcription completed: {len(segments)} segments, detected language='{info.language}' "
                f"({info.language_probability:.2f}), duration={info.duration:.1f}s"
            )

            return {
                "text": full_text,
                "segments": segments,
                "language": info.language,
                "language_probability": round(info.language_probability, 3),
                "duration": round(info.duration, 2),
            }

        except Exception as e:
            logger.error(f"Error during Whisper transcription: {e}")
            raise WhisperServiceException(f"Transcription failed: {e}") from e

    def save_transcript_files(
        self,
        transcription_result: Dict[str, Any],
        output_dir: Path,
    ) -> Tuple[Path, Path]:
        """
        Saves both human-readable 'transcript.txt' and structured 'transcript.json'.

        Returns:
            (txt_path, json_path)
        """
        out_d = Path(output_dir)
        out_d.mkdir(parents=True, exist_ok=True)

        txt_file = out_d / "transcript.txt"
        json_file = out_d / "transcript.json"

        # 1. Write plain text transcript
        txt_content = transcription_result.get("text", "")
        txt_file.write_text(txt_content, encoding="utf-8")

        # 2. Write structured JSON transcript
        with open(str(json_file), "w", encoding="utf-8") as f:
            json.dump(transcription_result, f, indent=2, ensure_ascii=False)

        logger.info(f"Saved transcript files -> TXT: {txt_file}, JSON: {json_file}")
        return txt_file, json_file


whisper_service = WhisperService()
