"""API routes for meeting management, playback, exports, reprocessing, and system diagnostics."""
import io
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import settings
from app.processing import find_recording, run_post_processing
from app.database import db, BotState, Meeting, MeetingPlatform
from app.database.models import (
    MeetingCreate,
    MeetingStatusResponse,
    MeetingAccount,
    MeetingAccountCreate,
    MeetingAccountUpdate,
    User,
    UserLogin,
    UserSignup,
    UserResponse,
    UserProfileUpdate,
)
from app.api.auth import (
    get_current_user,
    get_optional_user,
    rate_limiter,
    hash_password,
    verify_password,
    dummy_verify_password,
    generate_session_token,
    hash_session_token,
    generate_csrf_token,
    get_client_ip,
    SESSION_DURATION_DAYS,
)
from app.meet import coordinator
from app.transcription.deepgram_service import transcriber as whisper_service
from app.summarization.ollama_service import ollama_service
from app.platforms import detect_platform

router = APIRouter(prefix="/meetings", tags=["meetings"])
uploads_router = APIRouter(prefix="/uploads", tags=["uploads"])
accounts_router = APIRouter(prefix="/accounts", tags=["accounts"])
system_router = APIRouter(prefix="/system", tags=["system"])


@router.post("", response_model=Meeting, status_code=status.HTTP_201_CREATED)
async def create_meeting(
    payload: Optional[MeetingCreate] = Body(default=None),
    current_user: User = Depends(get_current_user),
):
    """Create a new meeting using the supplied meeting URL or Zoom credentials.

    With no URL (and no Zoom meeting_id) a scratch note is created instead: platform UNKNOWN,
    empty meet_url, status IDLE, usable for typing notes without a bot.
    """
    payload = payload or MeetingCreate()
    if not payload.meet_url and not payload.meeting_id:
        scratch = db.create_meeting(
            meet_url="",
            platform=MeetingPlatform.UNKNOWN,
            user_id=current_user.id,
            title=(payload.title or None),
        )
        return scratch
    try:
        effective_url = payload.get_effective_meet_url()
        platform = payload.platform or detect_platform(effective_url)
        # Bind the meeting to the authenticated user's ID
        meeting_user_id = current_user.id
        meeting = db.create_meeting(
            meet_url=effective_url,
            platform=platform,
            user_id=meeting_user_id,
            meeting_account_id=payload.meeting_account_id,
            title=payload.title,
        )
        effective_display_name = payload.display_name
        is_zoom_or_teams = platform in (MeetingPlatform.ZOOM, MeetingPlatform.TEAMS, "ZOOM", "TEAMS")
        if is_zoom_or_teams:
            if not effective_display_name or effective_display_name == "AI Meeting Bot":
                if current_user and current_user.full_name:
                    effective_display_name = current_user.full_name

        if payload.passcode or effective_display_name:
            coordinator.register_join_params(
                meeting.id,
                passcode=payload.passcode,
                display_name=effective_display_name,
            )
        return meeting
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create meeting: {str(e)}",
        )


async def _launch_login_browser(account_id: Optional[str] = None):
    import sys
    import threading
    from app.meet.browser import MeetBrowser

    loop = asyncio.get_running_loop()
    if sys.platform == "win32" and isinstance(loop, getattr(asyncio, "SelectorEventLoop", ())):
        def _runner():
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
            sub_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(sub_loop)
            try:
                async def _inner():
                    b = MeetBrowser(account_id=account_id, headless=False)
                    await b.launch()
                    page = await b.get_or_create_page()
                    await page.goto("https://accounts.google.com")
                sub_loop.run_until_complete(_inner())
            finally:
                pass
        t = threading.Thread(target=_runner, daemon=True)
        t.start()
    else:
        browser = MeetBrowser(account_id=account_id, headless=False)
        await browser.launch()
        page = await browser.get_or_create_page()
        await page.goto("https://accounts.google.com")


@router.post("/auth-browser")
async def launch_auth_browser():
    """Launch a non-headless Chrome window to allow manual Google sign-in."""
    await _launch_login_browser(None)
    return {
        "status": "ok",
        "message": "Chrome launched for Google authentication. Complete login in the opened browser window.",
    }


# ============================================================================
# Meeting Accounts Endpoints
# ============================================================================

def _owned_account(account_id: str, current_user: User):
    """Return the account only if it belongs to the caller; otherwise 404 (never reveal other users' accounts)."""
    acc = db.get_meeting_account(account_id)
    if not acc or acc.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    return acc


@accounts_router.get("", response_model=List[MeetingAccount])
async def list_accounts(current_user: User = Depends(get_current_user)):
    """List the signed-in user's meeting accounts."""
    return db.list_meeting_accounts(current_user.id)


@accounts_router.post("", response_model=MeetingAccount, status_code=status.HTTP_201_CREATED)
async def create_account(payload: MeetingAccountCreate, current_user: User = Depends(get_current_user)):
    """Create a new meeting account with its own isolated browser profile."""
    try:
        account = db.create_meeting_account(
            user_id=current_user.id,
            email=payload.email,
            display_name=payload.display_name,
            platform=payload.platform,
            is_default=payload.is_default,
        )
        return account
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create account: {str(e)}",
        )


@accounts_router.get("/{account_id}", response_model=MeetingAccount)
async def get_account(account_id: str, current_user: User = Depends(get_current_user)):
    """Get details for one of the caller's meeting accounts."""
    return _owned_account(account_id, current_user)


@accounts_router.patch("/{account_id}/default", response_model=MeetingAccount)
async def set_default_account(account_id: str, current_user: User = Depends(get_current_user)):
    """Set the specified account as the default account."""
    acc = _owned_account(account_id, current_user)
    updated = db.set_default_meeting_account(current_user.id, acc.id)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Failed to set default account")
    return updated


@accounts_router.delete("/{account_id}")
async def delete_account(account_id: str, current_user: User = Depends(get_current_user)):
    """Delete one of the caller's meeting accounts."""
    acc = _owned_account(account_id, current_user)
    if not db.delete_meeting_account(acc.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    return {"status": "ok", "deleted": acc.id}


@accounts_router.post("/{account_id}/auth-browser")
async def launch_account_auth_browser(account_id: str, current_user: User = Depends(get_current_user)):
    """Launch a non-headless Chrome window using this account's isolated browser profile."""
    acc = _owned_account(account_id, current_user)

    await _launch_login_browser(acc.id)
    return {
        "status": "ok",
        "account_id": acc.id,
        "email": acc.email,
        "message": f"Chrome launched with profile for account '{acc.display_name}'. Complete login in the opened browser window.",
    }


@router.post("/{meeting_id}/start", response_model=MeetingStatusResponse)
async def start_meeting_bot(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Start the meeting bot for the given meeting ID."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    if not meeting.meet_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This is a scratch note with no meeting URL; the bot cannot join it.",
        )

    # Prevent starting if already active
    active_states = {
        BotState.LAUNCHING_BROWSER,
        BotState.OPENING_MEET,
        BotState.PRE_JOIN,
        BotState.JOINING,
        BotState.IN_MEETING,
        BotState.RECORDING,
    }
    if meeting.status in active_states:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bot is already active in state '{meeting.status}'",
        )

    # Trigger background coordinator pipeline
    await coordinator.start_meeting(meeting_id=meeting.id, meet_url=meeting.meet_url)

    updated = db.get_meeting(meeting_id) or meeting

    return MeetingStatusResponse(
        id=updated.id,
        status=updated.status,
        error_message=updated.error_message,
        started_at=updated.started_at,
        ended_at=updated.ended_at,
    )


@router.post("/{meeting_id}/stop", response_model=MeetingStatusResponse)
async def stop_meeting_bot(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Stop the meeting bot cleanly and allow transcription/summarization to complete."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    # Signal coordinator to stop recording and proceed with post-meeting pipeline
    await coordinator.stop_meeting(meeting_id=meeting_id)

    updated = db.get_meeting(meeting_id) or meeting

    return MeetingStatusResponse(
        id=updated.id,
        status=updated.status,
        error_message=updated.error_message,
        started_at=updated.started_at,
        ended_at=updated.ended_at,
    )


UPLOAD_TYPES = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/mp4": ".m4a",
}


def _finalize_uploaded_audio(
    meeting_id: str,
    dest: Path,
    background_tasks: BackgroundTasks,
) -> MeetingStatusResponse:
    (settings.meetings_dir / meeting_id / "source.txt").write_text("EXTENSION", encoding="utf-8")
    db.update_artifacts(meeting_id, audio_path=str(dest))
    db.update_status(meeting_id, BotState.MEETING_ENDED, ended_at=datetime.now().isoformat())
    background_tasks.add_task(run_post_processing, meeting_id, dest)
    return MeetingStatusResponse(id=meeting_id, status=BotState.MEETING_ENDED)


_UPLOAD_ID_RE = re.compile(r"^rec-\d{10,16}$")
_MAX_PART_BYTES = 20 * 1024 * 1024


def _incoming_dir(user_id: str, upload_id: str) -> Path:
    if not _UPLOAD_ID_RE.match(upload_id):
        raise HTTPException(status_code=400, detail="Invalid upload_id.")
    return settings.meetings_dir.parent / "incoming" / user_id / upload_id


class UploadCompleteRequest(BaseModel):
    upload_id: str
    parts: int
    bytes: int


@uploads_router.post("/{upload_id}/parts/{n}")
async def upload_part(
    upload_id: str,
    n: int,
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """Store one chunked upload part for the current user."""
    if n < 0 or n >= 10000:
        raise HTTPException(status_code=400, detail="Invalid part index.")
    upload_dir = _incoming_dir(current_user.id, upload_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    part_path = upload_dir / f"{n}.part"
    tmp_path = upload_dir / f"{n}.part.tmp"
    max_total_bytes = settings.max_upload_mb * 1024 * 1024
    existing_other = sum(
        p.stat().st_size for p in upload_dir.glob("*.part") if p.name != part_path.name
    )
    written = 0
    try:
        with open(tmp_path, "wb") as f:
            async for chunk in request.stream():
                written += len(chunk)
                if written > _MAX_PART_BYTES:
                    raise HTTPException(status_code=413, detail="Part exceeds 20 MB limit.")
                if existing_other + written > max_total_bytes:
                    raise HTTPException(status_code=413, detail="Recording is too large.")
                f.write(chunk)
        tmp_path.replace(part_path)
    except HTTPException:
        tmp_path.unlink(missing_ok=True)
        raise
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return {"ok": True, "part": n, "bytes": written}


@uploads_router.delete("/{upload_id}")
async def delete_upload(
    upload_id: str,
    current_user: User = Depends(get_current_user),
):
    """Delete all uploaded parts for upload_id belonging to the current user."""
    upload_dir = _incoming_dir(current_user.id, upload_id)
    if upload_dir.exists():
        shutil.rmtree(upload_dir, ignore_errors=True)
    return {"ok": True}


@router.post(
    "/{meeting_id}/upload-audio",
    response_model=MeetingStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_meeting_audio(
    meeting_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
):
    """Receive a recording made by the browser extension and start processing."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(status_code=404, detail=f"Meeting '{meeting_id}' not found")
    if meeting.status != BotState.IDLE:
        raise HTTPException(status_code=409, detail="This meeting already has a recording or a bot run.")
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    ext = UPLOAD_TYPES.get(ctype)
    if not ext:
        raise HTTPException(status_code=415, detail=f'Unsupported audio type: {ctype or "none"}')
    db.ensure_meeting_folders(meeting_id)
    dest = settings.meetings_dir / meeting_id / "audio" / f"meeting_upload{ext}"
    max_bytes = settings.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with open(dest, "wb") as f:
            async for chunk in request.stream():
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(status_code=413, detail="Recording is too large.")
                f.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    if written < 2048:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Recording is empty or too short.")
    return _finalize_uploaded_audio(meeting_id, dest, background_tasks)


@router.post(
    "/{meeting_id}/upload-complete",
    response_model=MeetingStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def complete_chunked_upload(
    meeting_id: str,
    payload: UploadCompleteRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
):
    """Assemble uploaded parts into meeting_upload.webm and start processing."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(status_code=404, detail=f"Meeting '{meeting_id}' not found")
    if meeting.status != BotState.IDLE:
        raise HTTPException(status_code=409, detail="This meeting already has a recording or a bot run.")
    upload_dir = _incoming_dir(current_user.id, payload.upload_id)
    if payload.parts < 1 or payload.parts > 10000:
        raise HTTPException(status_code=400, detail="Invalid parts count.")
    if not upload_dir.is_dir():
        raise HTTPException(status_code=400, detail="Missing upload parts.")
    expected = {f"{i}.part" for i in range(payload.parts)}
    actual = {p.name for p in upload_dir.glob("*.part")}
    if actual != expected:
        raise HTTPException(status_code=400, detail="Missing or unexpected upload parts.")
    part_paths = [upload_dir / f"{i}.part" for i in range(payload.parts)]
    total_bytes = sum(p.stat().st_size for p in part_paths)
    if total_bytes != payload.bytes or total_bytes < 2048:
        raise HTTPException(status_code=400, detail="Upload size mismatch or recording too short.")
    if total_bytes > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Recording is too large.")
    db.ensure_meeting_folders(meeting_id)
    dest = settings.meetings_dir / meeting_id / "audio" / "meeting_upload.webm"
    try:
        with open(dest, "wb") as out:
            for p in part_paths:
                with open(p, "rb") as src:
                    shutil.copyfileobj(src, out, length=1024 * 1024)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    resp = _finalize_uploaded_audio(meeting_id, dest, background_tasks)
    shutil.rmtree(upload_dir, ignore_errors=True)
    return resp


@router.post("/{meeting_id}/retry-processing", response_model=MeetingStatusResponse, status_code=status.HTTP_202_ACCEPTED)
async def retry_processing(meeting_id: str, background_tasks: BackgroundTasks, current_user: User = Depends(get_current_user)):
    """Re-run transcript, notes and summary for a meeting that ended in ERROR."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(status_code=404, detail=f"Meeting '{meeting_id}' not found")
    if meeting.status != BotState.ERROR:
        raise HTTPException(status_code=409, detail="Only failed meetings can be retried.")
    audio = find_recording(meeting_id)
    if not audio:
        raise HTTPException(status_code=404, detail="No recording found for this meeting.")
    if db.reset_for_retry(meeting_id) == 0:
        raise HTTPException(status_code=409, detail="Only failed meetings can be retried.")
    background_tasks.add_task(run_post_processing, meeting_id, audio)
    return MeetingStatusResponse(id=meeting_id, status=BotState.MEETING_ENDED)


@router.get("", response_model=List[Meeting])
async def list_meetings(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    q: Optional[str] = Query(default=None, max_length=200),
    folder_id: Optional[str] = None,
    trashed: bool = False,
    current_user: User = Depends(get_current_user),
):
    """List meetings for the authenticated user (trash hidden unless trashed=true)."""
    if folder_id and not db.get_folder(folder_id, current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found")
    return db.list_meetings(
        limit=limit, offset=offset, user_id=current_user.id,
        q=q, folder_id=folder_id, trashed=trashed,
    )


@router.get("/{meeting_id}", response_model=Meeting)
async def get_meeting_details(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Get full meeting details by ID."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )
    return meeting


@router.get("/{meeting_id}/status", response_model=MeetingStatusResponse)
async def get_meeting_status(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Get the current state and error status of the bot."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    return MeetingStatusResponse(
        id=meeting.id,
        status=meeting.status,
        error_message=meeting.error_message,
        started_at=meeting.started_at,
        ended_at=meeting.ended_at,
    )


@router.api_route("/{meeting_id}/audio", methods=["GET", "HEAD"])
async def get_meeting_audio(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Stream or download the meeting audio recording."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    if meeting.audio_path and Path(meeting.audio_path).exists():
        audio_path = Path(meeting.audio_path)
    else:
        audio_path = find_recording(meeting_id)

    if not audio_path or not audio_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audio recording for meeting '{meeting_id}' not found",
        )

    media_types = {
        ".wav": "audio/wav",
        ".webm": "audio/webm",
        ".ogg": "audio/ogg",
        ".m4a": "audio/mp4",
    }
    return FileResponse(
        path=str(audio_path),
        media_type=media_types.get(audio_path.suffix.lower(), "application/octet-stream"),
        filename=f"meeting_{meeting_id}{audio_path.suffix}",
    )


@router.delete("/{meeting_id}/audio")
async def delete_meeting_audio(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Delete audio files for a meeting while keeping transcript, notes, and summary."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )
    if meeting.status not in (BotState.IDLE, BotState.COMPLETED, BotState.ERROR, BotState.STOPPED):
        raise HTTPException(status_code=409, detail="Wait until processing has finished.")
    audio_dir = settings.meetings_dir / meeting_id / "audio"
    removed = 0
    if audio_dir.exists():
        for path in audio_dir.iterdir():
            if path.is_file():
                path.unlink()
                removed += 1
    db.update_artifacts(meeting_id, audio_path="")
    return {"removed": removed}


@router.get("/{meeting_id}/transcript")
async def get_meeting_transcript(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Get the meeting transcript text."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    content = None
    if meeting.transcript_txt_path:
        p = Path(meeting.transcript_txt_path)
        if p.exists():
            content = p.read_text(encoding="utf-8")

    if not content:
        # Fallback to standard meeting transcript file
        txt_path = settings.meetings_dir / meeting_id / "transcript" / "transcript.txt"
        if txt_path.exists():
            content = txt_path.read_text(encoding="utf-8")

    return {
        "meeting_id": meeting.id,
        "status": meeting.status,
        "available": content is not None,
        "transcript": content,
    }


@router.get("/{meeting_id}/notes")
async def get_meeting_notes(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Get AI generated meeting notes."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    content = None
    if meeting.notes_path:
        p = Path(meeting.notes_path)
        if p.exists():
            content = p.read_text(encoding="utf-8")

    if not content:
        # Fallback to standard notes file
        notes_path = settings.meetings_dir / meeting_id / "notes" / "notes.md"
        if notes_path.exists():
            content = notes_path.read_text(encoding="utf-8")

    return {
        "meeting_id": meeting.id,
        "status": meeting.status,
        "available": content is not None,
        "notes": content,
    }


@router.get("/{meeting_id}/summary")
async def get_meeting_summary(meeting_id: str, current_user: User = Depends(get_current_user)):
    """Get AI generated meeting summary."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    content = None
    if meeting.summary_path:
        p = Path(meeting.summary_path)
        if p.exists():
            content = p.read_text(encoding="utf-8")

    if not content:
        # Fallback to standard summary file
        summary_path = settings.meetings_dir / meeting_id / "summary" / "summary.md"
        if summary_path.exists():
            content = summary_path.read_text(encoding="utf-8")

    return {
        "meeting_id": meeting.id,
        "status": meeting.status,
        "available": content is not None,
        "summary": content,
    }


@router.get("/{meeting_id}/export")
async def export_meeting_report(
    meeting_id: str,
    format: str = Query(default="markdown", pattern="^(markdown|json|zip)$"),
    current_user: User = Depends(get_current_user),
):
    """Export meeting artifacts in Markdown, JSON, or ZIP format."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    # Load artifacts content
    notes_content = ""
    summary_content = ""
    transcript_text = ""
    transcript_json = None

    if meeting.notes_path and Path(meeting.notes_path).exists():
        notes_content = Path(meeting.notes_path).read_text(encoding="utf-8")
    if meeting.summary_path and Path(meeting.summary_path).exists():
        summary_content = Path(meeting.summary_path).read_text(encoding="utf-8")
    if meeting.transcript_txt_path and Path(meeting.transcript_txt_path).exists():
        transcript_text = Path(meeting.transcript_txt_path).read_text(encoding="utf-8")
    if meeting.transcript_json_path and Path(meeting.transcript_json_path).exists():
        try:
            transcript_json = json.loads(Path(meeting.transcript_json_path).read_text(encoding="utf-8"))
        except Exception:
            transcript_json = None

    if format == "markdown":
        md_export = f"""# Meeting Report — {meeting.id}

- **Google Meet URL:** {meeting.meet_url}
- **Status:** {meeting.status}
- **Created At:** {meeting.created_at}
- **Started At:** {meeting.started_at or 'N/A'}
- **Ended At:** {meeting.ended_at or 'N/A'}

---

{summary_content or '*(No executive summary available)*'}

---

{notes_content or '*(No structured notes available)*'}

---

## Meeting Transcript

```
{transcript_text or '(No transcript available)'}
```
"""
        return Response(
            content=md_export,
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="meeting_{meeting_id}.md"'},
        )

    elif format == "json":
        json_export = {
            "meeting_id": meeting.id,
            "meet_url": meeting.meet_url,
            "status": meeting.status,
            "created_at": meeting.created_at,
            "started_at": meeting.started_at,
            "ended_at": meeting.ended_at,
            "summary": summary_content,
            "notes": notes_content,
            "transcript_text": transcript_text,
            "transcript_details": transcript_json,
            "artifacts": {
                "audio": meeting.audio_path,
                "transcript_txt": meeting.transcript_txt_path,
                "transcript_json": meeting.transcript_json_path,
                "notes": meeting.notes_path,
                "summary": meeting.summary_path,
            },
        }
        return Response(
            content=json.dumps(json_export, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="meeting_{meeting_id}.json"'},
        )

    elif format == "zip":
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            if meeting.audio_path and Path(meeting.audio_path).exists():
                zf.write(meeting.audio_path, arcname="audio/meeting.wav")
            if meeting.transcript_txt_path and Path(meeting.transcript_txt_path).exists():
                zf.write(meeting.transcript_txt_path, arcname="transcript/transcript.txt")
            if meeting.transcript_json_path and Path(meeting.transcript_json_path).exists():
                zf.write(meeting.transcript_json_path, arcname="transcript/transcript.json")
            if meeting.notes_path and Path(meeting.notes_path).exists():
                zf.write(meeting.notes_path, arcname="notes/notes.md")
            if meeting.summary_path and Path(meeting.summary_path).exists():
                zf.write(meeting.summary_path, arcname="summary/summary.md")

            # Always include the consolidated markdown report
            consolidated_md = f"""# Meeting Package — {meeting.id}
URL: {meeting.meet_url}
Date: {meeting.created_at}

{summary_content}

{notes_content}

## Transcript
{transcript_text}
"""
            zf.writestr("README.md", consolidated_md)

        buffer.seek(0)
        return Response(
            content=buffer.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="meeting_{meeting_id}.zip"'},
        )


@router.post("/{meeting_id}/reprocess", response_model=Meeting)
async def reprocess_meeting(
    meeting_id: str,
    action: str = Query(default="all", pattern="^(all|transcription|notes|summary)$"),
    current_user: User = Depends(get_current_user),
):
    """Regenerate transcript, notes, or summary on-demand from existing recordings."""
    meeting = db.get_meeting(meeting_id)
    if not meeting or meeting.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting '{meeting_id}' not found",
        )

    audio_dir = settings.meetings_dir / meeting_id / "audio"
    transcript_dir = settings.meetings_dir / meeting_id / "transcript"
    notes_dir = settings.meetings_dir / meeting_id / "notes"
    summary_dir = settings.meetings_dir / meeting_id / "summary"

    # 1. Reprocess transcription if requested
    if action in {"all", "transcription"}:
        target_audio = audio_dir / "meeting_16k.wav"
        if not target_audio.exists():
            target_audio = audio_dir / "meeting.wav"

        if target_audio.exists():
            result = whisper_service.transcribe(target_audio)
            txt_path, json_path = whisper_service.save_transcript_files(result, transcript_dir)
            db.update_artifacts(
                meeting_id,
                transcript_txt_path=str(txt_path),
                transcript_json_path=str(json_path),
            )

    # 2. Read transcript text
    transcript_file = transcript_dir / "transcript.txt"
    transcript_text = transcript_file.read_text(encoding="utf-8") if transcript_file.exists() else ""

    # 3. Reprocess notes
    if action in {"all", "notes"}:
        notes_content = ollama_service.generate_notes(transcript_text)
        notes_dir.mkdir(parents=True, exist_ok=True)
        notes_file = notes_dir / "notes.md"
        notes_file.write_text(notes_content, encoding="utf-8")
        db.update_artifacts(meeting_id, notes_path=str(notes_file))

    # 4. Reprocess summary
    if action in {"all", "summary"}:
        summary_content = ollama_service.generate_summary(transcript_text)
        summary_dir.mkdir(parents=True, exist_ok=True)
        summary_file = summary_dir / "summary.md"
        summary_file.write_text(summary_content, encoding="utf-8")
        db.update_artifacts(meeting_id, summary_path=str(summary_file))

    updated = db.get_meeting(meeting_id)
    return updated


@system_router.get("/auth-status")
async def get_system_auth_status(request: Request):
    """Returns whether the active web session has an authenticated Zorva user account."""
    user = await get_optional_user(request)
    if user:
        return {
            "is_signed_in": True,
            "email": user.email,
            "full_name": user.full_name,
            "id": user.id,
        }

    return {
        "is_signed_in": False,
        "email": None,
        "full_name": None,
        "id": None,
        "message": "User is not signed in.",
    }


@system_router.patch("/profile", response_model=UserResponse)
async def update_user_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
):
    """Update the authenticated user's full name."""
    updated_user = db.update_user_full_name(current_user.id, payload.full_name)
    if not updated_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    return UserResponse(
        id=updated_user.id,
        email=updated_user.email,
        full_name=updated_user.full_name,
        created_at=updated_user.created_at,
    )


@system_router.post("/signup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def signup_system_user(
    request: Request,
    response: Response,
    payload: UserSignup,
):
    """Register a new user account with secure password hashing and establish a server session."""
    ip = get_client_ip(request)
    is_limited, retry_after = rate_limiter.is_rate_limited(ip, payload.email)
    if is_limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many attempts. Please try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    # Check if user already exists (case-insensitive check)
    existing_user = db.get_user_by_email(payload.email)
    if existing_user:
        rate_limiter.record_failure(ip, payload.email)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists.",
        )

    # Hash password with PBKDF2-HMAC-SHA256 (600,000 iterations)
    salt, pwd_hash = hash_password(payload.password)
    user = db.create_user(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=pwd_hash,
        salt=salt,
    )

    # Create server session
    raw_token, token_hash = generate_session_token()
    csrf_token = generate_csrf_token()
    expires_at = (datetime.now(timezone.utc) + timedelta(days=SESSION_DURATION_DAYS)).isoformat()
    db.create_session(
        token_hash=token_hash,
        user_id=user.id,
        expires_at=expires_at,
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )

    # Set secure HttpOnly session cookie and accessible CSRF token cookie
    is_https = request.url.scheme == "https"
    response.set_cookie(
        key="zorva_session",
        value=raw_token,
        max_age=SESSION_DURATION_DAYS * 86400,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https,
    )
    response.set_cookie(
        key="zorva_csrf",
        value=csrf_token,
        max_age=SESSION_DURATION_DAYS * 86400,
        path="/",
        httponly=False,
        samesite="lax",
        secure=is_https,
    )

    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        created_at=user.created_at,
    )


@system_router.post("/login")
async def login_system_user(
    request: Request,
    response: Response,
    payload: UserLogin,
):
    """Authenticate with email and password and establish a server session."""
    ip = get_client_ip(request)
    is_limited, retry_after = rate_limiter.is_rate_limited(ip, payload.email)
    if is_limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Please try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.get_user_by_email(payload.email)
    if not user or not user.password_hash or not user.salt:
        # Mitigate timing attack
        dummy_verify_password()
        rate_limiter.record_failure(ip, payload.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    valid = verify_password(payload.password, user.salt, user.password_hash)
    if not valid:
        rate_limiter.record_failure(ip, payload.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    # Authentication succeeded
    rate_limiter.record_success(ip, payload.email)

    # Invalidate previous session on server if switching accounts
    old_token = request.cookies.get("zorva_session")
    if old_token:
        db.delete_session(hash_session_token(old_token))

    raw_token, token_hash = generate_session_token()
    csrf_token = generate_csrf_token()
    expires_at = (datetime.now(timezone.utc) + timedelta(days=SESSION_DURATION_DAYS)).isoformat()
    db.create_session(
        token_hash=token_hash,
        user_id=user.id,
        expires_at=expires_at,
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )

    is_https = request.url.scheme == "https"
    response.set_cookie(
        key="zorva_session",
        value=raw_token,
        max_age=SESSION_DURATION_DAYS * 86400,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https,
    )
    response.set_cookie(
        key="zorva_csrf",
        value=csrf_token,
        max_age=SESSION_DURATION_DAYS * 86400,
        path="/",
        httponly=False,
        samesite="lax",
        secure=is_https,
    )

    return {
        "status": "ok",
        "is_signed_in": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
        },
    }


@system_router.post("/logout")
async def logout_system_user(request: Request, response: Response):
    """Invalidate session and clear authentication cookies."""
    raw_token = request.cookies.get("zorva_session")
    if not raw_token:
        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            raw_token = auth_header.split(" ", 1)[1].strip()

    if raw_token:
        from app.api.auth import hash_session_token
        db.delete_session(hash_session_token(raw_token))

    response.delete_cookie(key="zorva_session", path="/")
    response.delete_cookie(key="zorva_csrf", path="/")
    response.delete_cookie(key="zorva_auth_session", path="/")

    return {"status": "ok", "is_signed_in": False, "message": "Logged out successfully."}


@system_router.post("/extension-token")
async def create_extension_token(request: Request, current_user: User = Depends(get_current_user)):
    """Mint a long-lived token for the browser extension (shown once)."""
    raw_token, token_hash = generate_session_token()
    expires_at = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    db.create_session(
        token_hash=token_hash,
        user_id=current_user.id,
        expires_at=expires_at,
        ip_address=get_client_ip(request),
        user_agent="zorva-extension-upload",
    )
    return {
        "token": raw_token,
        "expires_at": expires_at,
        "extension_ids": sorted(settings.extension_id_set),
    }


@system_router.post("/extension-token/revoke")
async def revoke_extension_tokens(current_user: User = Depends(get_current_user)):
    """Revoke all extension upload tokens belonging to the current user."""
    revoked = db.delete_user_extension_sessions(current_user.id)
    return {"status": "ok", "revoked": revoked}


@accounts_router.get("/{account_id}/auth-status")
async def get_account_auth_status(account_id: str, current_user: User = Depends(get_current_user)):
    """Returns whether the specified account browser profile has an authenticated Google account."""
    from app.meet.browser import is_profile_authenticated
    acc = _owned_account(account_id, current_user)
    return is_profile_authenticated(acc.id)


@system_router.get("/status")
async def get_system_diagnostics(current_user: User = Depends(get_current_user)):
    """Diagnostic health check for Gemini API, Whisper, loopback audio devices, and Google Auth."""
    from app.meet.browser import is_profile_authenticated

    gemini_ok = ollama_service.check_health()
    gemini_models = ollama_service.list_models() if gemini_ok else []
    auth_info = is_profile_authenticated(None)

    # Check loopback audio
    try:
        from app.audio.capture import AudioCapture
        audio_device_info = AudioCapture.get_device_status(settings.audio_device_index)
    except Exception as e:
        audio_device_info = {"loopback_available": False, "device_name": None, "error": str(e)}

    return {
        "status": "ok",
        "bot_display_name": settings.bot_display_name,
        "google_auth": auth_info,
        "gemini": {
            "online": gemini_ok,
            "model": settings.gemini_model,
            "available_models": gemini_models,
        },
        "ollama": {
            "online": gemini_ok,
            "base_url": settings.ollama_base_url,
            "target_model": settings.gemini_model,
            "available_models": gemini_models,
        },
        "whisper": {
            "model": settings.whisper_model,
            "device": settings.whisper_device,
            "compute_type": settings.whisper_compute_type,
            "beam_size": settings.whisper_beam_size,
        },
        "audio": audio_device_info,
    }
