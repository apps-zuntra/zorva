"""Post-recording processing for uploaded audio: transcript -> notes -> summary."""
import logging
import shutil
import time
from pathlib import Path
from typing import Optional

from app.config import settings
from app.database import db, BotState
from app.transcription.deepgram_service import transcriber
from app.summarization.ollama_service import ollama_service

logger = logging.getLogger(__name__)

NO_SPEECH_MARKERS = ("(No speech recorded)", "(No speech detected in audio)")
UPLOAD_NAMES = ["meeting_upload.webm", "meeting_upload.ogg", "meeting_upload.m4a", "meeting_upload.wav"]


def find_recording(meeting_id: str) -> Optional[Path]:
    """Best audio file for a meeting: an extension upload first, then the bot's WAV files."""
    audio_dir = settings.meetings_dir / meeting_id / "audio"
    for name in UPLOAD_NAMES + ["meeting_16k.wav", "meeting.wav"]:
        if (audio_dir / name).exists():
            return audio_dir / name
    return None


def delete_old_audio(days: int) -> int:
    """Delete audio files in meetings/*/audio/* older than `days` days. Returns files removed."""
    if days <= 0 or not settings.meetings_dir.exists():
        return 0
    cutoff = time.time() - days * 86400
    removed = 0
    for path in settings.meetings_dir.glob("*/audio/*"):
        if path.is_file() and path.stat().st_mtime < cutoff:
            path.unlink()
            removed += 1
    return removed


def delete_old_incoming(days: int = 2) -> int:
    """Delete incoming/<user_id>/<upload_id> folders older than `days` days."""
    incoming_root = settings.meetings_dir.parent / "incoming"
    if days <= 0 or not incoming_root.exists():
        return 0
    cutoff = time.time() - days * 86400
    removed = 0
    for user_dir in incoming_root.iterdir():
        if not user_dir.is_dir():
            continue
        for upload_dir in user_dir.iterdir():
            if upload_dir.is_dir() and upload_dir.stat().st_mtime < cutoff:
                shutil.rmtree(upload_dir, ignore_errors=True)
                removed += 1
    return removed


def run_post_processing(meeting_id: str, audio_path: Path) -> None:
    base = settings.meetings_dir / meeting_id
    transcript_dir = base / "transcript"
    notes_dir = base / "notes"
    summary_dir = base / "summary"
    is_upload = audio_path.name.startswith("meeting_upload")  # stereo: mic left, tab right

    db.update_status(meeting_id, BotState.TRANSCRIBING)
    try:
        result = transcriber.transcribe(audio_path, multichannel=is_upload)
        transcript_text = result.get("text", "")
        logger.info(f"[{meeting_id}] Transcribed with {result.get('provider', 'whisper')}")
        if not transcript_text.strip() or any(m in transcript_text for m in NO_SPEECH_MARKERS):
            raise RuntimeError("No speech found in the recording. Check the microphone and the tab audio.")
        txt_path, json_path = transcriber.save_transcript_files(result, transcript_dir)
        db.update_artifacts(
            meeting_id,
            transcript_txt_path=str(txt_path),
            transcript_json_path=str(json_path),
        )
    except Exception as e:
        logger.error(f"[{meeting_id}] Transcription failed: {e}")
        db.update_status(meeting_id, BotState.ERROR, error_message=f"Transcription failed: {e}")
        return

    notes_failed = False
    summary_failed = False

    db.update_status(meeting_id, BotState.GENERATING_NOTES)
    try:
        notes = ollama_service.generate_notes(transcript_text)
        notes_dir.mkdir(parents=True, exist_ok=True)
        notes_path = notes_dir / "notes.md"
        notes_path.write_text(notes, encoding="utf-8")
        db.update_artifacts(meeting_id, notes_path=str(notes_path))
    except Exception as e:
        notes_failed = True
        logger.error(f"[{meeting_id}] Notes failed: {e}")

    db.update_status(meeting_id, BotState.GENERATING_SUMMARY)
    try:
        summary = ollama_service.generate_summary(transcript_text)
        summary_dir.mkdir(parents=True, exist_ok=True)
        summary_path = summary_dir / "summary.md"
        summary_path.write_text(summary, encoding="utf-8")
        db.update_artifacts(meeting_id, summary_path=str(summary_path))
    except Exception as e:
        summary_failed = True
        logger.error(f"[{meeting_id}] Summary failed: {e}")

    if notes_failed and summary_failed:
        warn = "Notes and the summary could not be generated. The transcript is saved. Press Enhance to create notes."
        db.update_status(meeting_id, BotState.COMPLETED, error_message=warn)
    elif notes_failed:
        warn = "Notes could not be generated. The transcript is saved. Press Enhance to try again."
        db.update_status(meeting_id, BotState.COMPLETED, error_message=warn)
    elif summary_failed:
        warn = "The summary could not be generated. Your transcript and notes are saved."
        db.update_status(meeting_id, BotState.COMPLETED, error_message=warn)
    else:
        db.update_status(meeting_id, BotState.COMPLETED)
