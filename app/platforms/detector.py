"""Meeting URL platform detection."""
import re
from urllib.parse import urlparse
from app.database.models import MeetingPlatform


def detect_platform(url: str) -> MeetingPlatform:
    """
    Detect the meeting platform from the given URL string.

    Supports:
    - Google Meet: meet.google.com
    - Zoom: *.zoom.us
    - Microsoft Teams: teams.microsoft.com, teams.live.com
    """
    if not url:
        return MeetingPlatform.UNKNOWN

    clean_url = url.strip().lower()
    
    # Handle protocol-relative or missing protocol
    if not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url

    try:
        parsed = urlparse(clean_url)
        hostname = parsed.hostname or ""
    except Exception:
        return MeetingPlatform.UNKNOWN

    # Google Meet
    if hostname == "meet.google.com" or hostname.endswith(".meet.google.com"):
        return MeetingPlatform.GOOGLE_MEET

    # Zoom
    if hostname == "zoom.us" or hostname.endswith(".zoom.us"):
        return MeetingPlatform.ZOOM

    # Microsoft Teams
    if (
        hostname == "teams.microsoft.com"
        or hostname.endswith(".teams.microsoft.com")
        or hostname == "teams.live.com"
        or hostname.endswith(".teams.live.com")
        or hostname == "teams.cloud.microsoft"
        or hostname.endswith(".teams.cloud.microsoft")
    ):
        return MeetingPlatform.TEAMS

    # Check for direct path signatures
    if "meet.google.com" in clean_url:
        return MeetingPlatform.GOOGLE_MEET
    if "zoom.us" in clean_url:
        return MeetingPlatform.ZOOM
    if "teams.microsoft.com" in clean_url or "teams.live.com" in clean_url:
        return MeetingPlatform.TEAMS

    return MeetingPlatform.UNKNOWN
