"""Microsoft Teams active call monitor, Stop Bot, and Leave Meeting execution."""
import asyncio
import inspect
import logging
from typing import Optional
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError
from app.teams.selectors import TEAMS_SELECTORS

logger = logging.getLogger(__name__)


class TeamsMonitor:
    """Monitors Microsoft Teams call state and executes reliable Leave Meeting flow."""

    def __init__(self, page: Page):
        self.page = page
        self._stop_event = asyncio.Event()
        self._stop_requested = False
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None

    def request_stop(self) -> None:
        """Signals the monitor to abort call polling immediately and trigger leave."""
        logger.info("[TEAMS MONITOR] Stop requested for Teams meeting.")
        self._stop_requested = True
        if self._loop and self._loop.is_running():
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except Exception:
                try:
                    self._stop_event.set()
                except Exception:
                    pass
        else:
            try:
                self._stop_event.set()
            except Exception:
                pass

    async def is_still_in_meeting(self) -> bool:
        """Check if bot is actively inside the Microsoft Teams meeting."""
        if self._stop_requested:
            return False
        if not self.page:
            return False
        try:
            if self.page.is_closed() is True:
                return False
        except Exception:
            pass

        # 1. Check if Call Ended / Left / Removed element is visible
        for sel in TEAMS_SELECTORS["call_ended_indicators"]:
            if self._stop_requested:
                return False
            try:
                if await self.page.locator(sel).first.is_visible(timeout=150):
                    logger.info(f"[TEAMS MONITOR] Detected Teams call ended element: {sel}")
                    return False
            except Exception:
                pass

        # 2. Check if in-meeting toolbar or controls are visible
        for indicator in TEAMS_SELECTORS["in_meeting_indicators"]:
            if self._stop_requested:
                return False
            try:
                if await self.page.locator(indicator).first.is_visible(timeout=250):
                    return True
            except Exception:
                continue

        return True

    async def _reveal_meeting_controls(self) -> None:
        """Move cursor into viewport to ensure auto-hidden Teams in-call toolbar is active."""
        if not self.page:
            return
        try:
            if self.page.is_closed() is True:
                return
            logger.info("[TEAMS LEAVE] Revealing meeting controls via cursor movement...")
            if hasattr(self.page, "mouse") and hasattr(self.page.mouse, "move"):
                res = self.page.mouse.move(600, 400)
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    await res
        except Exception as e:
            logger.debug(f"[TEAMS LEAVE] Notice during controls reveal: {e}")

    async def _find_leave_button(self, timeout_sec: float = 3.0):
        """Locate the exact Teams Leave / Hang Up button."""
        start = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start < timeout_sec:
            for sel in TEAMS_SELECTORS["leave_buttons"]:
                try:
                    loc = self.page.locator(sel).first
                    if await loc.is_visible(timeout=250):
                        logger.info(f"[TEAMS LEAVE] Leave button located with selector: {sel}")
                        return loc
                except Exception:
                    continue
            await asyncio.sleep(0.2)
        return None

    async def _find_confirmation_button(self, timeout_sec: float = 2.0):
        """Locate the Leave Meeting confirmation popover button if present."""
        start = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start < timeout_sec:
            for sel in TEAMS_SELECTORS["leave_confirmation_buttons"]:
                try:
                    loc = self.page.locator(sel).first
                    if await loc.is_visible(timeout=200):
                        logger.info(f"[TEAMS LEAVE] Leave confirmation button located with selector: {sel}")
                        return loc
                except Exception:
                    continue
            await asyncio.sleep(0.2)
        return None

    async def wait_until_left_meeting(self, timeout_seconds: float = 12.0) -> bool:
        """
        Verify actual departure using observable DOM state:
        - Call ended / 'You left the meeting' indicator appears
        - Page closed
        - In-meeting controls completely disappear
        """
        logger.info(f"[TEAMS LEAVE] Waiting for actual departure (timeout={timeout_seconds}s)...")
        start = asyncio.get_event_loop().time()

        consecutive_gone_count = 0

        while asyncio.get_event_loop().time() - start < timeout_seconds:
            # 1. Page closed
            try:
                if self.page and self.page.is_closed() is True:
                    logger.info("[TEAMS LEAVE] Departure confirmed: Browser page is closed.")
                    return True
            except Exception:
                pass

            # 2. Check call ended indicators
            for sel in TEAMS_SELECTORS["call_ended_indicators"]:
                try:
                    if await self.page.locator(sel).first.is_visible(timeout=150):
                        logger.info(f"[TEAMS LEAVE] Departure confirmed: Call ended indicator found ({sel}).")
                        return True
                except Exception:
                    pass

            # 3. Check in-meeting toolbar indicators
            in_meeting_found = False
            for sel in TEAMS_SELECTORS["in_meeting_indicators"]:
                try:
                    if await self.page.locator(sel).first.is_visible(timeout=150):
                        in_meeting_found = True
                        break
                except Exception:
                    pass

            if not in_meeting_found:
                consecutive_gone_count += 1
                if consecutive_gone_count >= 2:
                    logger.info("[TEAMS LEAVE] Departure confirmed: In-meeting controls are no longer present.")
                    return True
            else:
                consecutive_gone_count = 0

            await asyncio.sleep(0.4)

        logger.warning("[TEAMS LEAVE] Departure could not be confirmed within timeout.")
        return False

    async def leave_meeting(self) -> bool:
        """
        Execute normal Microsoft Teams Leave Meeting interaction:
        1. Reveal controls
        2. Locate Leave button
        3. Keyboard-first activation (Focus -> Enter)
        4. Detect confirmation dialog
        5. Fallback to 1 pointer click if keyboard activation fails
        6. Activate confirmation button if present
        7. Verify actual departure via wait_until_left_meeting()
        """
        logger.info("[TEAMS LEAVE] Executing Teams Leave Meeting sequence...")
        if not self.page:
            return False
        try:
            if self.page.is_closed() is True:
                return True
        except Exception:
            pass

        # 1. Reveal controls
        await self._reveal_meeting_controls()

        # 2. Locate Leave button
        leave_btn = await self._find_leave_button(timeout_sec=3.0)
        if not leave_btn:
            # Check if call already ended
            logger.info("[TEAMS LEAVE] Leave button not found. Checking if meeting already ended...")
            for sel in TEAMS_SELECTORS["call_ended_indicators"]:
                try:
                    if await self.page.locator(sel).first.is_visible(timeout=200):
                        logger.info("[TEAMS LEAVE] Meeting was already ended.")
                        return True
                except Exception:
                    pass
            logger.warning("[TEAMS LEAVE] Leave button could not be located in Teams UI.")
            return False

        # 3. Keyboard-first activation
        logger.info("[TEAMS LEAVE] Focusing Leave button")
        try:
            res = leave_btn.focus()
            if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                await res
        except Exception as e:
            logger.debug(f"[TEAMS LEAVE] Focus notice: {e}")

        # Verify active element
        try:
            active_is_btn = await self.page.evaluate(
                "el => document.activeElement === el || el.contains(document.activeElement)",
                leave_btn,
            )
            logger.info(f"[TEAMS LEAVE] Active element is Leave button = {active_is_btn}")
        except Exception:
            pass

        logger.info("[TEAMS LEAVE] Activating Leave with keyboard Enter")
        try:
            if hasattr(self.page, "keyboard") and hasattr(self.page.keyboard, "press"):
                res = self.page.keyboard.press("Enter")
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    await res
        except Exception as e:
            logger.debug(f"[TEAMS LEAVE] Keyboard press notice: {e}")

        # Check for confirmation dialog or immediate departure
        confirm_btn = await self._find_confirmation_button(timeout_sec=2.0)
        if confirm_btn:
            logger.info("[TEAMS LEAVE] Leave confirmation detected")
            logger.info("[TEAMS LEAVE] Focusing Leave confirmation")
            try:
                res = confirm_btn.focus()
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    await res
            except Exception:
                pass
            logger.info("[TEAMS LEAVE] Activating Leave confirmation with keyboard Enter")
            try:
                if hasattr(self.page, "keyboard") and hasattr(self.page.keyboard, "press"):
                    res = self.page.keyboard.press("Enter")
                    if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                        await res
            except Exception:
                pass
        else:
            # Check if keyboard activation succeeded in initiating departure
            has_left_early = await self.wait_until_left_meeting(timeout_seconds=2.0)
            if has_left_early:
                logger.info("[TEAMS LEAVE] Keyboard activation confirmed departure.")
                return True

            # Fallback to single pointer click
            logger.info("[TEAMS LEAVE] Keyboard activation did not produce confirmation / departure")
            logger.info("[TEAMS LEAVE] Falling back to one pointer click")
            try:
                await leave_btn.click(timeout=3000)
            except Exception as e:
                logger.warning(f"[TEAMS LEAVE] Pointer click notice: {e}")

            # Re-check for confirmation dialog
            confirm_btn_fallback = await self._find_confirmation_button(timeout_sec=2.0)
            if confirm_btn_fallback:
                logger.info("[TEAMS LEAVE] Leave confirmation detected after pointer click")
                try:
                    await confirm_btn_fallback.click(timeout=3000)
                except Exception as e:
                    logger.warning(f"[TEAMS LEAVE] Confirmation click notice: {e}")

        # 4. Strictly verify actual departure
        departure_confirmed = await self.wait_until_left_meeting(timeout_seconds=10.0)
        if departure_confirmed:
            logger.info("[TEAMS LEAVE] Departure confirmed.")
            return True
        else:
            logger.warning("[TEAMS LEAVE] Departure could not be confirmed.")
            return False

    async def monitor_until_end(self, poll_interval_sec: float = 2.0) -> bool:
        """
        Polls meeting state until ended or stop requested.
        When stop is requested, executes leave_meeting() and returns departure confirmation result.
        """
        while not self._stop_event.is_set():
            if not await self.is_still_in_meeting():
                logger.info("[TEAMS MONITOR] Bot is no longer in Teams meeting.")
                return True
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_interval_sec)
                break
            except asyncio.TimeoutError:
                pass

        if self._stop_event.is_set() or self._stop_requested:
            logger.info("[TEAMS MONITOR] Stop triggered. Initiating Teams Leave Meeting...")
            return await self.leave_meeting()

        return True
