"""Meeting platform integrations package."""
from app.platforms.base import BasePlatformAdapter
from app.platforms.detector import detect_platform
from app.platforms.google_meet import GoogleMeetAdapter
from app.platforms.registry import get_platform_adapter, UnsupportedPlatformException

__all__ = [
    "BasePlatformAdapter",
    "detect_platform",
    "GoogleMeetAdapter",
    "get_platform_adapter",
    "UnsupportedPlatformException",
]
