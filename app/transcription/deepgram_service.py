"""Deepgram pre-recorded speech-to-text (REST, no SDK). Same result shape as WhisperService."""
import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

from app.config import settings
from app.transcription.whisper_service import WhisperService, WhisperServiceException, format_timestamp

logger = logging.getLogger(__name__)

DEEPGRAM_URL = "https://api.deepgram.com/v1/listen"
AUDIO_CONTENT_TYPES = {".wav": "audio/wav", ".webm": "audio/webm", ".ogg": "audio/ogg", ".m4a": "audio/mp4"}


class DeepgramService:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or settings.deepgram_api_key
        self.model = model or settings.deepgram_model

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def transcribe(self, audio_path: Path, language: Optional[str] = None, multichannel: bool = False) -> Dict[str, Any]:
        path = Path(audio_path)
        if not path.exists():
            raise WhisperServiceException(f"Audio file not found: {path}")
        if not self.configured:
            raise WhisperServiceException("DEEPGRAM_API_KEY is not set.")

        params = {
            "model": self.model,
            "smart_format": "true",
            "punctuate": "true",
            "diarize": "true",
            "utterances": "true",
            "language": language or settings.deepgram_language,
        }
        if multichannel:
            params["multichannel"] = "true"
        content_type = AUDIO_CONTENT_TYPES.get(path.suffix.lower(), "audio/wav")
        headers = {"Authorization": f"Token {self.api_key}", "Content-Type": content_type}

        data = None
        for attempt in range(3):
            try:
                with open(path, "rb") as f:
                    resp = httpx.post(DEEPGRAM_URL, params=params, headers=headers, content=f, timeout=600)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            except httpx.HTTPError as e:
                if attempt == 2:
                    raise WhisperServiceException(f"Deepgram request failed: {e}") from e
                time.sleep(2 ** attempt)
        return self._parse(data or {}, multichannel)

    @staticmethod
    def _parse(data: Dict[str, Any], multichannel: bool = False) -> Dict[str, Any]:
        duration = float(data.get("metadata", {}).get("duration", 0.0) or 0.0)
        utterances = sorted(
            data.get("results", {}).get("utterances") or [],
            key=lambda u: float(u["start"]),
        )
        speakers_per_channel = {}
        for u in utterances:
            speakers_per_channel.setdefault(int(u.get("channel") or 0), set()).add(u.get("speaker"))
        segments, lines = [], []
        for idx, u in enumerate(utterances):
            text = (u.get("transcript") or "").strip()
            if not text:
                continue
            start, end = float(u["start"]), float(u["end"])
            speaker = u.get("speaker")
            channel = u.get("channel")
            num = int(speaker) + 1 if speaker is not None else None
            if multichannel and channel is not None:
                ch = int(channel)
                several = len(speakers_per_channel.get(ch, ())) > 1
                if ch == 0:   # microphone
                    label = f"Me {num}" if (several and num) else "Me"
                else:         # meeting tab
                    label = f"Them {num}" if num else "Them"
            else:
                label = f"Speaker {num}" if num else None
            segments.append({
                "id": idx,
                "start": round(start, 2),
                "end": round(end, 2),
                "timestamp": f"[{format_timestamp(start)} -> {format_timestamp(end)}]",
                "text": text,
                "speaker": label,
                "confidence": round(float(u.get("confidence", 0.0)), 3),
            })
            prefix = f"{label}: " if label else ""
            lines.append(f"[{format_timestamp(start)}] {prefix}{text}")
        channels = data.get("results", {}).get("channels") or [{}]
        lang = channels[0].get("detected_language", "en")
        return {
            "text": "\n".join(lines) if lines else "[00:00:00] (No speech detected in audio)",
            "segments": segments,
            "language": lang,
            "language_probability": 1.0,
            "duration": round(duration, 2),
            "provider": "deepgram",
        }

    # Same on-disk format as the Whisper path.
    save_transcript_files = WhisperService.save_transcript_files


class Transcriber:
    """Facade: Deepgram when configured, local Whisper as the fallback."""

    def __init__(self):
        self.deepgram = DeepgramService()
        self.whisper = WhisperService()

    def transcribe(self, audio_path: Path, multichannel: bool = False, **kwargs) -> Dict[str, Any]:
        logger.info(
            "STT: provider setting=%s, deepgram key present=%s",
            settings.stt_provider,
            self.deepgram.configured,
        )
        if settings.stt_provider.lower() == "deepgram" and self.deepgram.configured:
            try:
                result = self.deepgram.transcribe(audio_path, multichannel=multichannel)
                logger.info("STT: transcribed with Deepgram")
                return result
            except Exception as e:
                logger.error(f"Deepgram failed, falling back to local Whisper: {e}")
        logger.info("STT: transcribing with local Whisper")
        path = Path(audio_path)
        if path.suffix.lower() != ".wav":
            from app.audio.processor import AudioProcessor
            path = AudioProcessor.convert_to_wav_mono_16k(path)
        result = self.whisper.transcribe(path, **kwargs)
        result.setdefault("provider", "whisper")
        return result

    def save_transcript_files(self, result, output_dir):
        return self.whisper.save_transcript_files(result, output_dir)


transcriber = Transcriber()
