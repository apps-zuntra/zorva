"""Base interface for meeting platform adapters."""
from abc import ABC, abstractmethod
from playwright.async_api import Page
from app.database.models import MeetingPlatform


class BasePlatformAdapter(ABC):
    """Abstract base class defining the contract for meeting platform integrations."""

    @property
    @abstractmethod
    def platform(self) -> MeetingPlatform:
        """The platform type this adapter handles."""
        pass

    @abstractmethod
    async def join(
        self,
        page: Page,
        meet_url: str,
        display_name: str,
        timeout_sec: int = 120,
    ) -> bool:
        """
        Execute the pre-join preparation and entry sequence on the meeting page.
        Mutes audio/video, sets display name if applicable, and clicks join.
        """
        pass

    @abstractmethod
    async def is_in_meeting(self, page: Page) -> bool:
        """Check if the browser is currently inside the active meeting."""
        pass

    @abstractmethod
    async def leave_meeting(self, page: Page) -> None:
        """Cleanly leave the active meeting."""
        pass
