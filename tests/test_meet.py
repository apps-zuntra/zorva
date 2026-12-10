import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path

from app.meet.browser import MeetBrowser
from app.meet.joiner import MeetJoiner, MEET_SELECTORS, MeetAccessDeniedException, MeetJoinException
from app.meet.monitor import MeetMonitor
from app.meet.coordinator import MeetingCoordinator
from app.database import db, BotState
from app.config import settings


def test_meet_selectors_definitions():
    """Ensure all required selector categories are defined with valid rules."""
    required_keys = [
        "dismiss_popups",
        "name_input",
        "mic_button",
        "cam_button",
        "join_button",
        "waiting_indicator",
        "denied_indicator",
        "in_meeting_indicator",
    ]
    for key in required_keys:
        assert key in MEET_SELECTORS, f"Missing selector category: {key}"
        assert len(MEET_SELECTORS[key]) > 0, f"Selector list empty for: {key}"


def test_meet_joiner_display_name():
    joiner = MeetJoiner(display_name="Custom Bot Name")
    assert joiner.display_name == "Custom Bot Name"

    default_joiner = MeetJoiner()
    assert default_joiner.display_name == settings.bot_display_name


@pytest.mark.anyio
async def test_meet_joiner_pre_join_steps():
    """Verify joiner interacts with page elements to mute mic/cam, set name, and join."""
    mock_page = MagicMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.keyboard = MagicMock()
    mock_page.keyboard.press = AsyncMock()

    mock_locator = MagicMock()
    mock_locator.is_visible = AsyncMock(return_value=True)
    mock_locator.inner_text = AsyncMock(return_value="Join now")
    mock_locator.click = AsyncMock()
    mock_locator.fill = AsyncMock()
    mock_locator.first = mock_locator

    mock_page.locator.return_value = mock_locator

    joiner = MeetJoiner(display_name="TestBot")

    # Mock confirm_in_meeting to succeed immediately
    with patch.object(joiner, "confirm_in_meeting", new_callable=AsyncMock) as mock_confirm:
        success = await joiner.join(mock_page, "https://meet.google.com/test-meet-123")
        assert success is True
        mock_page.goto.assert_called_once()
        mock_confirm.assert_called_once()


@pytest.mark.anyio
async def test_meet_monitor_detection():
    mock_page = MagicMock()
    mock_page.is_closed = MagicMock(return_value=False)

    call_ended_loc = MagicMock()
    call_ended_loc.first = call_ended_loc
    call_ended_loc.is_visible = AsyncMock(return_value=False)

    in_meeting_loc = MagicMock()
    in_meeting_loc.first = in_meeting_loc
    in_meeting_loc.is_visible = AsyncMock(return_value=True)

    def mock_locator_router(selector):
        if selector in MEET_SELECTORS["in_meeting_indicator"]:
            return in_meeting_loc
        return call_ended_loc

    mock_page.locator.side_effect = mock_locator_router

    monitor = MeetMonitor(mock_page)
    still_in = await monitor.is_still_in_meeting()
    assert still_in is True


@pytest.mark.anyio
async def test_coordinator_start_and_stop(tmp_path):
    temp_db_path = tmp_path / "test_coord.db"
    db.db_path = temp_db_path
    settings.data_dir = str(tmp_path)
    db.init_db()

    meeting = db.create_meeting("https://meet.google.com/abc-defg-hij")
    coordinator = MeetingCoordinator()

    # Mock the internal pipeline
    with patch.object(coordinator, "_run_pipeline", new_callable=AsyncMock) as mock_pipeline:
        await coordinator.start_meeting(meeting.id, meeting.meet_url)
        assert meeting.id in coordinator._active_sessions
        await coordinator.stop_meeting(meeting.id)
        assert meeting.id not in coordinator._active_sessions


def test_windows_event_loop_policy():
    """Verify that on Windows, the event loop policy is configured for Proactor (subprocess support)."""
    import asyncio
    import sys
    import app.main  # noqa: F401

    if sys.platform == "win32":
        policy = asyncio.get_event_loop_policy()
        assert isinstance(policy, asyncio.WindowsProactorEventLoopPolicy), (
            f"Expected WindowsProactorEventLoopPolicy on Windows, got {type(policy)}"
        )



@pytest.mark.anyio
async def test_continue_as_guest_clicks_when_gate_visible():
    """If Meet shows 'Continue as guest', the joiner clicks it."""
    page = MagicMock()
    page.wait_for_timeout = AsyncMock()
    loc = MagicMock()
    loc.first = loc
    loc.is_visible = AsyncMock(return_value=True)
    loc.click = AsyncMock()
    page.locator.return_value = loc

    assert await MeetJoiner(display_name="TestBot").continue_as_guest(page, wait_sec=0) is True
    loc.click.assert_awaited_once()


@pytest.mark.anyio
async def test_continue_as_guest_skips_when_signed_in():
    """If the gate is not shown (signed in), nothing is clicked."""
    page = MagicMock()
    page.wait_for_timeout = AsyncMock()
    loc = MagicMock()
    loc.first = loc
    loc.is_visible = AsyncMock(return_value=False)
    loc.click = AsyncMock()
    page.locator.return_value = loc

    await MeetJoiner(display_name="TestBot").continue_as_guest(page, wait_sec=0)
    loc.click.assert_not_awaited()


@pytest.mark.anyio
async def test_confirm_in_meeting_denied_raises_quickly():
    """Denied join (including curly apostrophe text) must raise MeetAccessDeniedException immediately."""
    import time

    assert any("'" in s for s in MEET_SELECTORS["denied_indicator"])
    assert any("\u2019" in s for s in MEET_SELECTORS["denied_indicator"])

    page = MagicMock()
    page.is_closed = MagicMock(return_value=False)

    denied_loc = MagicMock()
    denied_loc.first = denied_loc
    denied_loc.is_visible = AsyncMock(return_value=True)

    other_loc = MagicMock()
    other_loc.first = other_loc
    other_loc.is_visible = AsyncMock(return_value=False)

    curly_selector = '*:has-text("You can\u2019t join this call")'
    page.locator.side_effect = lambda sel: denied_loc if sel == curly_selector else other_loc

    start = time.monotonic()
    with pytest.raises(MeetAccessDeniedException):
        await MeetJoiner(display_name="TestBot").confirm_in_meeting(page, timeout_sec=120)
    assert (time.monotonic() - start) < 2.0
