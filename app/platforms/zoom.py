"""Zoom platform adapter implementation."""
import logging
from typing import Optional
from playwright.async_api import Page
from app.database.models import MeetingPlatform
from app.platforms.base import BasePlatformAdapter
from app.zoom.joiner import ZoomJoiner
from app.zoom.monitor import ZoomMonitor

logger = logging.getLogger(__name__)


class ZoomAdapter(BasePlatformAdapter):
    """Platform adapter for Zoom Web Client integration."""

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.ZOOM

    async def join(
        self,
        page: Page,
        meet_url: str,
        display_name: str,
        timeout_sec: int = 120,
        passcode: Optional[str] = None,
        stop_check: Optional[any] = None,
        stop_event: Optional[any] = None,
        **kwargs,
    ) -> bool:
        """Execute Zoom Web Client automated guest joining workflow."""
        joiner = ZoomJoiner(display_name=display_name)
        return await joiner.join(
            page=page,
            meet_url=meet_url,
            display_name=display_name,
            passcode=passcode,
            timeout_sec=timeout_sec,
            stop_check=stop_check,
            stop_event=stop_event,
            **kwargs,
        )

    async def is_in_meeting(self, page: Page) -> bool:
        """Check if bot is currently inside the Zoom meeting."""
        monitor = ZoomMonitor(page=page)
        return await monitor.is_still_in_meeting()

    async def leave_meeting(self, page: Page) -> bool:
        """Cleanly leave the Zoom meeting. Returns True if confirmed, False otherwise."""
        monitor = ZoomMonitor(page=page)
        return await monitor.leave_meeting()

    def get_monitor(self, page: Page) -> ZoomMonitor:
        """Returns a ZoomMonitor instance for active call monitoring."""
        return ZoomMonitor(page=page)
