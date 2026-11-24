"""Registry and factory for meeting platform adapters."""
from typing import Dict, Type
from app.database.models import MeetingPlatform
from app.platforms.base import BasePlatformAdapter


class UnsupportedPlatformException(Exception):
    """Raised when an unsupported meeting platform is requested."""
    pass


def get_platform_adapter(platform: MeetingPlatform) -> BasePlatformAdapter:
    """
    Factory function returning an adapter instance for the specified platform.
    Raises UnsupportedPlatformException if the platform is not supported.
    """
    if platform == MeetingPlatform.GOOGLE_MEET:
        from app.platforms.google_meet import GoogleMeetAdapter
        return GoogleMeetAdapter()
    elif platform == MeetingPlatform.ZOOM:
        from app.platforms.zoom import ZoomAdapter
        return ZoomAdapter()
    elif platform == MeetingPlatform.TEAMS:
        from app.platforms.teams import TeamsAdapter
        return TeamsAdapter()
    else:
        raise UnsupportedPlatformException(f"Unsupported meeting platform: {platform}")

