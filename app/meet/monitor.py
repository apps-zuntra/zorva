"""Google Meet call monitor for end-of-call detection and clean exit."""
import asyncio
import logging
from typing import Optional, Callable, Awaitable
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from app.meet.joiner import MEET_SELECTORS

logger = logging.getLogger(__name__)

CALL_ENDED_SELECTORS = [
    '//span[contains(text(), "You left the meeting")]',
    '//div[contains(text(), "You left the meeting")]',
    '//span[contains(text(), "The call ended")]',
    '//div[contains(text(), "The call ended")]',
    '//span[contains(text(), "You\'ve been removed")]',
    '//div[contains(text(), "You\'ve been removed")]',
    '//span[contains(text(), "The host ended the meeting")]',
    '//div[contains(text(), "The host ended the meeting")]',
    '//button[contains(., "Rejoin")]',
    '//a[contains(., "Return to home screen")]',
]


class MeetMonitor:
    """Monitors an active meeting for termination, removal, or network disconnects."""

    def __init__(self, page: Page):
        self.page = page
        self._stop_requested = False

    def request_stop(self):
        """Signal monitor to stop and leave call."""
        self._stop_requested = True

    async def is_still_in_meeting(self) -> bool:
        """Check if bot is still inside the call."""
        if self.page.is_closed():
            return False

        # If any "Call ended" message is visible, meeting is over
        for sel in CALL_ENDED_SELECTORS:
            try:
                if await self.page.locator(sel).first.is_visible(timeout=300):
                    logger.info(f"Detected end-of-meeting element: {sel}")
                    return False
            except Exception:
                pass

        # Verify in-meeting controls are still present
        for indicator in MEET_SELECTORS["in_meeting_indicator"]:
            try:
                if await self.page.locator(indicator).first.is_visible(timeout=500):
                    return True
            except Exception:
                continue

        # If neither call-ended nor in-meeting indicators were found, wait slightly and check page state
        return not self.page.is_closed()

    async def leave_call(self) -> None:
        """Cleanly click the leave call button."""
        if self.page.is_closed():
            return

        for sel in MEET_SELECTORS["in_meeting_indicator"]:
            try:
                btn = self.page.locator(sel).first
                if await btn.is_visible(timeout=1000):
                    logger.info(f"Clicking leave call button: {sel}")
                    await btn.click()
                    await self.page.wait_for_timeout(1000)
                    return
            except Exception:
                continue

    async def monitor_until_end(self, poll_interval: float = 2.0) -> None:
        """
        Polls meeting status until call ends or user requests stop.
        """
        logger.info("Meeting monitor started. Monitoring call status...")

        while not self._stop_requested:
            try:
                still_in = await self.is_still_in_meeting()
                if not still_in:
                    logger.info("Meeting has ended.")
                    break
            except Exception as e:
                logger.warning(f"Error checking meeting status: {e}")
                if self.page.is_closed():
                    break

            await asyncio.sleep(poll_interval)

        if self._stop_requested:
            logger.info("Stop requested by user. Leaving meeting cleanly...")
            await self.leave_call()
