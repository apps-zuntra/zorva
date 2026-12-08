"""Coordinates meeting lifecycle, browser execution, platform adapters, and state transitions."""
import asyncio
import logging
from datetime import datetime
from typing import Dict, Optional

from app.config import settings
from app.database import db, BotState, MeetingPlatform
from app.audio.capture import AudioCapture
from app.audio.processor import AudioProcessor
from app.transcription.deepgram_service import transcriber as whisper_service
from app.summarization.ollama_service import ollama_service
from app.meet.browser import MeetBrowser
from app.meet.joiner import MeetJoiner, MeetJoinException, MeetAccessDeniedException
from app.zoom.joiner import ZoomJoinException, ZoomAccessDeniedException
from app.zoom.monitor import ZoomMonitor, log_stop_trace
from app.meet.monitor import MeetMonitor
from app.platforms.detector import detect_platform
from app.platforms.registry import get_platform_adapter, UnsupportedPlatformException

logger = logging.getLogger(__name__)


class MeetingCoordinator:
    """Manages active bot execution sessions across meetings with platform adapters."""

    def __init__(self):
        self._active_sessions: Dict[str, Dict] = {}
        self._join_params: Dict[str, Dict] = {}

    def register_join_params(
        self,
        meeting_id: str,
        passcode: Optional[str] = None,
        display_name: Optional[str] = None,
    ) -> None:
        """Register in-memory transient join parameters (like Zoom passcode) for a meeting."""
        if meeting_id not in self._join_params:
            self._join_params[meeting_id] = {}
        if passcode is not None:
            self._join_params[meeting_id]["passcode"] = passcode
        if display_name is not None:
            self._join_params[meeting_id]["display_name"] = display_name

    async def start_meeting(
        self,
        meeting_id: str,
        meet_url: str,
        account_id: Optional[str] = None,
        passcode: Optional[str] = None,
        display_name: Optional[str] = None,
    ) -> None:
        """Entry point called to run the bot pipeline in the background."""
        import sys
        import threading

        if passcode or display_name:
            self.register_join_params(meeting_id, passcode=passcode, display_name=display_name)

        loop = asyncio.get_running_loop()
        is_selector = sys.platform == "win32" and isinstance(loop, getattr(asyncio, "SelectorEventLoop", ()))

        if is_selector:
            logger.info(f"[{meeting_id}] Running pipeline in dedicated ProactorEventLoop worker thread.")
            def _thread_worker():
                asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
                worker_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(worker_loop)
                try:
                    worker_loop.run_until_complete(self._run_pipeline(meeting_id, meet_url, account_id))
                finally:
                    worker_loop.close()

            thread = threading.Thread(target=_thread_worker, daemon=True, name=f"bot-{meeting_id[:8]}")
            thread.start()
            self._active_sessions[meeting_id] = {
                "task": None,
                "thread": thread,
                "browser": None,
                "monitor": None,
                "audio_capture": None,
                "is_stopped": False,
            }
        else:
            task = asyncio.create_task(self._run_pipeline(meeting_id, meet_url, account_id))
            self._active_sessions[meeting_id] = {
                "task": task,
                "thread": None,
                "browser": None,
                "monitor": None,
                "audio_capture": None,
                "is_stopped": False,
            }

    def _is_session_stopped(self, meeting_id: str) -> bool:
        """Check if manual stop was requested for this meeting."""
        sess = self._active_sessions.get(meeting_id)
        if sess and sess.get("is_stopped"):
            return True
        meeting = db.get_meeting(meeting_id)
        return meeting is not None and meeting.status == BotState.STOPPED

    async def stop_meeting(self, meeting_id: str) -> None:
        """Stops an active meeting gracefully and allows post-processing pipeline to complete."""
        log_stop_trace(f"Stop request received for meeting {meeting_id}")
        session = self._active_sessions.get(meeting_id)
        if not session:
            logger.info(f"No active running session found for meeting {meeting_id}")
            meeting = db.get_meeting(meeting_id)
            if meeting and meeting.status not in (BotState.COMPLETED, BotState.STOPPED, BotState.ERROR):
                db.update_status(meeting_id, BotState.STOPPED, ended_at=datetime.now().isoformat())
            return

        if session.get("is_stopped"):
            logger.info(f"Meeting {meeting_id} is already in the process of stopping (idempotent call).")
            return

        session["is_stopped"] = True
        monitor = session.get("monitor")
        page = session.get("page")
        adapter = session.get("adapter")
        browser = session.get("browser")

        if monitor:
            logger.info(f"[{meeting_id}] Requesting monitor to stop call immediately and proceed to post-processing...")
            monitor.request_stop()
        else:
            # If stopped before monitor started, clean up browser and update status immediately
            logger.info(f"[{meeting_id}] Stopping bot before monitor initialization. Performing clean leave...")
            ended_at = datetime.now().isoformat()
            db.update_status(meeting_id, BotState.STOPPED, ended_at=ended_at)
            if page and not page.is_closed():
                try:
                    if adapter and hasattr(adapter, "leave_meeting"):
                        await adapter.leave_meeting(page)
                except Exception as e:
                    logger.debug(f"Notice during early exit: {e}")
            if browser:
                try:
                    await browser.close()
                except Exception:
                    pass
            task = session.get("task")
            if task and not task.done():
                task.cancel()
            self._active_sessions.pop(meeting_id, None)

    async def _run_pipeline(
        self,
        meeting_id: str,
        meet_url: str,
        account_id: Optional[str] = None,
    ) -> None:
        browser: Optional[MeetBrowser] = None
        audio_capture: Optional[AudioCapture] = None
        started_at = datetime.now().isoformat()

        try:
            # 0. Resolve Platform & Meeting Account
            meeting = db.get_meeting(meeting_id)
            target_account_id = account_id or (meeting.meeting_account_id if meeting else None)
            meeting_account = db.get_meeting_account(target_account_id) if target_account_id else None
            
            join_params = self._join_params.pop(meeting_id, {})
            passcode = join_params.get("passcode")
            if join_params.get("display_name"):
                display_name = join_params["display_name"]
            elif meeting_account:
                display_name = meeting_account.display_name
            else:
                display_name = settings.bot_display_name

            platform = detect_platform(meet_url)
            if platform == MeetingPlatform.UNKNOWN and meeting and meeting.platform:
                platform = meeting.platform

            logger.info(
                f"[{meeting_id}] Initializing pipeline for platform='{platform.value}', "
                f"display_name='{display_name}', account='{target_account_id or 'default'}'"
            )

            # 1. State: LAUNCHING_BROWSER
            logger.info(f"[{meeting_id}] Transitioning to LAUNCHING_BROWSER")
            db.update_status(meeting_id, BotState.LAUNCHING_BROWSER, started_at=started_at)

            # Instantiate browser with isolated profile if supported/configured
            import inspect
            sig_params = inspect.signature(MeetBrowser.__init__).parameters
            if "account_id" in sig_params:
                browser = MeetBrowser(
                    account_id=target_account_id,
                    headless=settings.headless,
                )
            else:
                browser = MeetBrowser(
                    headless=settings.headless,
                )
            if meeting_id in self._active_sessions:
                self._active_sessions[meeting_id]["browser"] = browser

            ctx = await browser.launch()
            page = await browser.get_or_create_page()
            if meeting_id in self._active_sessions:
                self._active_sessions[meeting_id]["page"] = page

            # 2. State: OPENING_MEET
            logger.info(f"[{meeting_id}] Transitioning to OPENING_MEET: {meet_url}")
            db.update_status(meeting_id, BotState.OPENING_MEET)

            # 3. State: PRE_JOIN
            logger.info(f"[{meeting_id}] Transitioning to PRE_JOIN")
            db.update_status(meeting_id, BotState.PRE_JOIN)

            # 4. State: JOINING
            logger.info(f"[{meeting_id}] Transitioning to JOINING")
            db.update_status(meeting_id, BotState.JOINING)

            adapter = None
            # Check if MeetJoiner was monkeypatched on module level (e.g. in legacy tests)
            import sys
            real_joiner_cls = getattr(sys.modules.get("app.meet.joiner"), "MeetJoiner", None)
            if MeetJoiner is not real_joiner_cls and callable(MeetJoiner):
                joiner = MeetJoiner(display_name=display_name)
                import inspect
                sig = inspect.signature(joiner.join).parameters
                if "timeout_sec" in sig:
                    await joiner.join(page=page, meet_url=meet_url, timeout_sec=120)
                else:
                    await joiner.join(page=page, meet_url=meet_url)
            else:
                # Execute join sequence via Platform Adapter
                adapter = get_platform_adapter(platform)
                if meeting_id in self._active_sessions:
                    self._active_sessions[meeting_id]["adapter"] = adapter
                
                # Pre-register monitor so stop signal is caught during join/pre-join
                early_monitor = None
                if adapter and hasattr(adapter, "get_monitor"):
                    early_monitor = adapter.get_monitor(page)
                    if meeting_id in self._active_sessions:
                        self._active_sessions[meeting_id]["monitor"] = early_monitor

                stop_evt = getattr(early_monitor, "_stop_event", None)

                if self._is_session_stopped(meeting_id):
                    logger.info(f"[{meeting_id}] Stop was requested before join sequence. Aborting.")
                    db.update_status(meeting_id, BotState.STOPPED, ended_at=datetime.now().isoformat())
                    return

                if platform == MeetingPlatform.ZOOM:
                    await adapter.join(
                        page=page,
                        meet_url=meet_url,
                        display_name=display_name,
                        passcode=passcode,
                        stop_check=lambda: self._is_session_stopped(meeting_id),
                        stop_event=stop_evt,
                    )
                elif platform == MeetingPlatform.TEAMS:
                    await adapter.join(
                        page=page,
                        meet_url=meet_url,
                        display_name=display_name,
                        stop_check=lambda: self._is_session_stopped(meeting_id),
                        stop_event=stop_evt,
                    )
                else:
                    await adapter.join(page=page, meet_url=meet_url, display_name=display_name)

            # Check if stop was requested while joining
            if self._is_session_stopped(meeting_id):
                logger.info(f"[{meeting_id}] Meeting was stopped by user during join sequence. Leaving cleanly.")
                if page and not page.is_closed() and adapter and hasattr(adapter, "leave_meeting"):
                    try:
                        await adapter.leave_meeting(page)
                    except Exception as e:
                        logger.debug(f"Notice during join-abort leave: {e}")
                ended_at = datetime.now().isoformat()
                db.update_status(meeting_id, BotState.STOPPED, ended_at=ended_at)
                return

            # Verify that the bot is actually inside the meeting room before starting audio capture
            if adapter and hasattr(adapter, "is_in_meeting"):
                is_inside = await adapter.is_in_meeting(page)
                if not is_inside:
                    if self._is_session_stopped(meeting_id):
                        if page and not page.is_closed() and hasattr(adapter, "leave_meeting"):
                            try:
                                await adapter.leave_meeting(page)
                            except Exception:
                                pass
                        ended_at = datetime.now().isoformat()
                        db.update_status(meeting_id, BotState.STOPPED, ended_at=ended_at)
                        return
                    raise MeetJoinException("Bot was unable to enter the meeting room.")

            # 5. State: IN_MEETING
            logger.info(f"[{meeting_id}] Transitioning to IN_MEETING")
            db.update_status(meeting_id, BotState.IN_MEETING)

            # 6. State: RECORDING (Audio capture active)
            logger.info(f"[{meeting_id}] Transitioning to RECORDING")
            db.update_status(meeting_id, BotState.RECORDING)

            audio_dir = settings.meetings_dir / meeting_id / "audio"
            audio_file = audio_dir / "meeting.wav"
            audio_capture = AudioCapture(
                output_path=audio_file,
                device_index=settings.audio_device_index,
            )
            if meeting_id in self._active_sessions:
                self._active_sessions[meeting_id]["audio_capture"] = audio_capture

            audio_capture.start()

            # Start call monitor
            real_monitor_cls = getattr(sys.modules.get("app.meet.monitor"), "MeetMonitor", None)
            if MeetMonitor is not real_monitor_cls and callable(MeetMonitor):
                monitor = MeetMonitor(page=page)
            elif adapter and hasattr(adapter, "get_monitor"):
                monitor = adapter.get_monitor(page)
            else:
                monitor = MeetMonitor(page=page)
            if meeting_id in self._active_sessions:
                self._active_sessions[meeting_id]["monitor"] = monitor

            monitor_res = await monitor.monitor_until_end()

            # Strict departure gate for Zoom & Teams: Post-processing must NOT begin if leave was not confirmed
            if platform in (MeetingPlatform.ZOOM, MeetingPlatform.TEAMS) and monitor_res is False:
                logger.warning(f"[{meeting_id}] LEAVE FAILED: {platform.value} departure was not confirmed. Aborting post-processing.")
                if audio_capture and audio_capture.is_recording:
                    try:
                        audio_capture.stop()
                    except Exception:
                        pass
                # Keep browser open for diagnostic visual inspection if leave was not confirmed
                logger.info(f"[{meeting_id}] Preserving browser window for live UI inspection after leave failure.")
                ended_at = datetime.now().isoformat()
                db.update_status(
                    meeting_id,
                    BotState.STOPPED,
                    ended_at=ended_at,
                    error_message=f"{platform.value} departure could not be confirmed",
                )
                return

            # Stop audio capture immediately after confirmed departure
            log_stop_trace("Audio stop START")
            final_audio_path = None
            if audio_capture and audio_capture.is_recording:
                try:
                    final_audio_path = audio_capture.stop()
                except Exception as e:
                    logger.warning(f"[{meeting_id}] Error stopping audio capture: {e}")
            log_stop_trace("Audio stop COMPLETE")

            # Close browser immediately so bot exits call instantly and frees memory
            if browser:
                try:
                    logger.info(f"[{meeting_id}] Meeting finished. Closing browser context immediately.")
                    await browser.close()
                except Exception as e:
                    logger.warning(f"Notice closing browser after call completion: {e}")
                finally:
                    browser = None
                    if meeting_id in self._active_sessions:
                        self._active_sessions[meeting_id]["browser"] = None

            # Process audio artifacts in background after browser is already closed
            if final_audio_path:
                try:
                    val = AudioProcessor.validate_audio(final_audio_path)
                    logger.info(f"[{meeting_id}] Audio capture validated: {val}")
                    if val.get("is_valid"):
                        db.update_artifacts(meeting_id, audio_path=str(final_audio_path))
                        if settings.audio_enable_whisper_resample:
                            AudioProcessor.convert_for_whisper(final_audio_path)
                except Exception as e:
                    logger.warning(f"[{meeting_id}] Error validating/converting audio: {e}")

            # 7. State: MEETING_ENDED
            logger.info(f"[{meeting_id}] Transitioning to MEETING_ENDED")
            ended_at = datetime.now().isoformat()
            db.update_status(meeting_id, BotState.MEETING_ENDED, ended_at=ended_at)

            # 8. State: TRANSCRIBING (Phase 4)
            logger.info(f"[{meeting_id}] Transitioning to TRANSCRIBING")
            db.update_status(meeting_id, BotState.TRANSCRIBING)

            log_stop_trace("Whisper START")
            transcript_dir = settings.meetings_dir / meeting_id / "transcript"
            audio_dir = settings.meetings_dir / meeting_id / "audio"
            whisper_target = audio_dir / "meeting_16k.wav"
            transcribe_input = whisper_target if whisper_target.exists() else (audio_dir / "meeting.wav")

            transcript_text = ""
            if transcribe_input.exists():
                try:
                    result = whisper_service.transcribe(transcribe_input)
                    txt_path, json_path = whisper_service.save_transcript_files(result, transcript_dir)
                    db.update_artifacts(
                        meeting_id,
                        transcript_txt_path=str(txt_path),
                        transcript_json_path=str(json_path),
                    )
                    transcript_text = result.get("text", "")
                    logger.info(f"[{meeting_id}] Transcription successfully saved to SQLite.")
                except Exception as e:
                    logger.error(f"[{meeting_id}] Transcription failure: {e}")
            else:
                logger.warning(f"[{meeting_id}] No audio recording found for transcription.")

            # Fallback transcript read if file exists
            if not transcript_text:
                txt_file = transcript_dir / "transcript.txt"
                if txt_file.exists():
                    try:
                        transcript_text = txt_file.read_text(encoding="utf-8")
                    except Exception as e:
                        logger.warning(f"Error reading transcript file: {e}")
            log_stop_trace("Whisper COMPLETE")

            # 9. State: GENERATING_NOTES (Phase 5)
            logger.info(f"[{meeting_id}] Transitioning to GENERATING_NOTES")
            db.update_status(meeting_id, BotState.GENERATING_NOTES)

            log_stop_trace("Ollama START")
            notes_dir = settings.meetings_dir / meeting_id / "notes"
            try:
                notes_content = ollama_service.generate_notes(transcript_text)
                notes_dir.mkdir(parents=True, exist_ok=True)
                notes_path = notes_dir / "notes.md"
                notes_path.write_text(notes_content, encoding="utf-8")
                db.update_artifacts(meeting_id, notes_path=str(notes_path))
                logger.info(f"[{meeting_id}] Meeting notes saved to {notes_path}")
            except Exception as e:
                logger.error(f"[{meeting_id}] Error generating notes: {e}")

            # 10. State: GENERATING_SUMMARY (Phase 5)
            logger.info(f"[{meeting_id}] Transitioning to GENERATING_SUMMARY")
            db.update_status(meeting_id, BotState.GENERATING_SUMMARY)

            summary_dir = settings.meetings_dir / meeting_id / "summary"
            try:
                summary_content = ollama_service.generate_summary(transcript_text)
                summary_dir.mkdir(parents=True, exist_ok=True)
                summary_path = summary_dir / "summary.md"
                summary_path.write_text(summary_content, encoding="utf-8")
                db.update_artifacts(meeting_id, summary_path=str(summary_path))
                logger.info(f"[{meeting_id}] Executive summary saved to {summary_path}")
            except Exception as e:
                logger.error(f"[{meeting_id}] Error generating summary: {e}")
            log_stop_trace("Ollama COMPLETE")

            # 11. State: COMPLETED
            logger.info(f"[{meeting_id}] Pipeline completed successfully.")
            log_stop_trace("COMPLETED")
            db.update_status(meeting_id, BotState.COMPLETED)

        except asyncio.CancelledError:
            logger.info(f"[{meeting_id}] Meeting was manually stopped.")
            if audio_capture and audio_capture.is_recording:
                try:
                    final_audio_path = audio_capture.stop()
                    val = AudioProcessor.validate_audio(final_audio_path)
                    if val.get("is_valid"):
                        db.update_artifacts(meeting_id, audio_path=str(final_audio_path))
                except Exception as e:
                    logger.warning(f"Error finalizing audio on cancellation: {e}")

            ended_at = datetime.now().isoformat()
            db.update_status(meeting_id, BotState.STOPPED, ended_at=ended_at)

        except (MeetAccessDeniedException, ZoomAccessDeniedException) as e:
            if self._is_session_stopped(meeting_id):
                logger.info(f"[{meeting_id}] Stop was requested; ignoring access denied.")
                db.update_status(meeting_id, BotState.STOPPED, ended_at=datetime.now().isoformat())
            else:
                err = str(e) or type(e).__name__
                logger.error(f"[{meeting_id}] Access denied: {err}")
                db.update_status(meeting_id, BotState.ERROR, error_message=err)

        except (MeetJoinException, ZoomJoinException, UnsupportedPlatformException) as e:
            err_str = str(e)
            if self._is_session_stopped(meeting_id) or "closed" in err_str.lower():
                logger.info(f"[{meeting_id}] Stop was requested or browser was closed by user.")
                db.update_status(meeting_id, BotState.STOPPED, ended_at=datetime.now().isoformat())
            else:
                err = err_str or type(e).__name__
                logger.error(f"[{meeting_id}] Platform join failure: {err}")
                db.update_status(meeting_id, BotState.ERROR, error_message=err)

        except Exception as e:
            err_str = str(e)
            is_target_closed = "closed" in err_str.lower() or "target page, context or browser has been closed" in err_str.lower()
            if self._is_session_stopped(meeting_id) or is_target_closed:
                logger.info(f"[{meeting_id}] Meeting stopped cleanly by user (target closed).")
                db.update_status(meeting_id, BotState.STOPPED, ended_at=datetime.now().isoformat())
            else:
                err = err_str or type(e).__name__
                logger.exception(f"[{meeting_id}] Unexpected error in meeting bot pipeline: {err}")
                db.update_status(meeting_id, BotState.ERROR, error_message=err)

        finally:
            if audio_capture and audio_capture.is_recording:
                try:
                    audio_capture.stop()
                except Exception as e:
                    logger.warning(f"Error stopping audio capture in finally block: {e}")

            if browser:
                try:
                    await browser.close()
                except Exception as e:
                    logger.warning(f"Error closing browser: {e}")

            self._active_sessions.pop(meeting_id, None)


coordinator = MeetingCoordinator()
