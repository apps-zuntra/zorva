"""Google Meet platform adapter implementation."""
import logging
from playwright.async_api import Page
from app.database.models import MeetingPlatform
from app.platforms.base import BasePlatformAdapter
from app.meet.joiner import MeetJoiner
from app.meet.monitor import MeetMonitor

logger = logging.getLogger(__name__)


class GoogleMeetAdapter(BasePlatformAdapter):
    """Platform adapter for Google Meet."""

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.GOOGLE_MEET

    async def join(
        self,
        page: Page,
        meet_url: str,
        display_name: str,
        timeout_sec: int = 120,
    ) -> bool:
        """Execute Google Meet joining workflow."""
        import sys
        coord_mod = sys.modules.get("app.meet.coordinator")
        joiner_cls = getattr(coord_mod, "MeetJoiner", MeetJoiner) if coord_mod else MeetJoiner
        joiner = joiner_cls(display_name=display_name)
        return await joiner.join(page=page, meet_url=meet_url, timeout_sec=timeout_sec)

    async def is_in_meeting(self, page: Page) -> bool:
        """Check if bot is currently inside Google Meet."""
        monitor = MeetMonitor(page=page)
        return await monitor.is_still_in_meeting()

    async def leave_meeting(self, page: Page) -> None:
        """Cleanly leave the Google Meet call."""
        monitor = MeetMonitor(page=page)
        await monitor.leave_call()

    def get_monitor(self, page: Page) -> MeetMonitor:
        """Returns a MeetMonitor instance for active call monitoring."""
        return MeetMonitor(page=page)
