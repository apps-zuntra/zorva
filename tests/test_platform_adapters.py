"""Tests for modular platform adapter registry and GoogleMeetAdapter."""
import pytest
from app.database.models import MeetingPlatform
from app.platforms.base import BasePlatformAdapter
from app.platforms.google_meet import GoogleMeetAdapter
from app.platforms.registry import get_platform_adapter, UnsupportedPlatformException


def test_registry_returns_google_meet_adapter():
    adapter = get_platform_adapter(MeetingPlatform.GOOGLE_MEET)
    assert isinstance(adapter, BasePlatformAdapter)
    assert isinstance(adapter, GoogleMeetAdapter)
    assert adapter.platform == MeetingPlatform.GOOGLE_MEET


from app.platforms.zoom import ZoomAdapter


def test_registry_returns_zoom_adapter():
    adapter = get_platform_adapter(MeetingPlatform.ZOOM)
    assert isinstance(adapter, BasePlatformAdapter)
    assert isinstance(adapter, ZoomAdapter)
    assert adapter.platform == MeetingPlatform.ZOOM


from app.platforms.teams import TeamsAdapter


def test_registry_returns_teams_adapter():
    adapter = get_platform_adapter(MeetingPlatform.TEAMS)
    assert isinstance(adapter, BasePlatformAdapter)
    assert isinstance(adapter, TeamsAdapter)
    assert adapter.platform == MeetingPlatform.TEAMS


def test_registry_raises_unsupported_for_unknown():
    with pytest.raises(UnsupportedPlatformException):
        get_platform_adapter(MeetingPlatform.UNKNOWN)
