"""Microsoft Teams platform adapter implementation."""
import logging
from typing import Optional
from playwright.async_api import Page
from app.database.models import MeetingPlatform
from app.platforms.base import BasePlatformAdapter
from app.teams.joiner import TeamsJoiner
from app.teams.monitor import TeamsMonitor

logger = logging.getLogger(__name__)


class TeamsAdapter(BasePlatformAdapter):
    """Platform adapter for Microsoft Teams Web Client integration."""

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.TEAMS

    async def join(
        self,
        page: Page,
        meet_url: str,
        display_name: str,
        timeout_sec: int = 120,
        stop_check: Optional[any] = None,
        stop_event: Optional[any] = None,
        **kwargs,
    ) -> bool:
        """Execute Microsoft Teams Web Client automated guest joining workflow."""
        joiner = TeamsJoiner(display_name=display_name)
        return await joiner.join(
            page=page,
            meet_url=meet_url,
            display_name=display_name,
            timeout_sec=timeout_sec,
            stop_check=stop_check,
            stop_event=stop_event,
            **kwargs,
        )

    async def is_in_meeting(self, page: Page) -> bool:
        """Check if bot is currently inside the Microsoft Teams meeting."""
        monitor = TeamsMonitor(page=page)
        return await monitor.is_still_in_meeting()

    async def leave_meeting(self, page: Page) -> bool:
        """Leave the Microsoft Teams meeting (Phase 1 stub)."""
        monitor = TeamsMonitor(page=page)
        return await monitor.leave_meeting()

    def get_monitor(self, page: Page) -> TeamsMonitor:
        """Returns a TeamsMonitor instance for active call monitoring."""
        return TeamsMonitor(page=page)
