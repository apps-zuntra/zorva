"""Tests for platform detection across Google Meet, Zoom, Teams, and generic URLs."""
import pytest
from app.database.models import MeetingPlatform
from app.platforms.detector import detect_platform


def test_detect_google_meet_standard():
    assert detect_platform("https://meet.google.com/abc-defg-hij") == MeetingPlatform.GOOGLE_MEET
    assert detect_platform("http://meet.google.com/xyz-uvwx-rst") == MeetingPlatform.GOOGLE_MEET


def test_detect_google_meet_with_query_params():
    url = "https://meet.google.com/abc-defg-hij?authuser=1&hl=en"
    assert detect_platform(url) == MeetingPlatform.GOOGLE_MEET


def test_detect_zoom_standard():
    assert detect_platform("https://zoom.us/j/1234567890") == MeetingPlatform.ZOOM
    assert detect_platform("https://company.zoom.us/s/987654321") == MeetingPlatform.ZOOM


def test_detect_teams_standard():
    assert detect_platform("https://teams.microsoft.com/l/meetup-join/19%3ameeting...") == MeetingPlatform.TEAMS
    assert detect_platform("https://teams.live.com/meet/987654321") == MeetingPlatform.TEAMS


def test_detect_teams_cloud_microsoft():
    assert detect_platform("https://teams.cloud.microsoft/v2/?meetingjoin=true") == MeetingPlatform.TEAMS
    assert detect_platform("https://teams.cloud.microsoft/l/meetup-join/19%3ameeting_abc%40thread.v2/0") == MeetingPlatform.TEAMS
    assert detect_platform("https://teams.cloud.microsoft/meet/9876543210") == MeetingPlatform.TEAMS
    assert detect_platform("https://teams.microsoft.com/v2/?meetingjoin=true") == MeetingPlatform.TEAMS


def test_detect_teams_lookalike_rejected():
    assert detect_platform("https://teams.cloud.microsoft.evil.com/x") != MeetingPlatform.TEAMS
    assert detect_platform("https://evilteams.cloud.microsoft/x") != MeetingPlatform.TEAMS


def test_detect_unknown_platform():
    assert detect_platform("https://unknown-meeting-app.com/room/123") == MeetingPlatform.UNKNOWN
    assert detect_platform("https://example.com") == MeetingPlatform.UNKNOWN
    assert detect_platform("") == MeetingPlatform.UNKNOWN
