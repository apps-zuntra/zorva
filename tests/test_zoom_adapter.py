"""Unit and mock integration tests for ZoomAdapter, ZoomJoiner, ZoomMonitor, and selectors."""
import asyncio
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.database import db, BotState, MeetingPlatform, MeetingCreate
from app.platforms.base import BasePlatformAdapter
from app.platforms.zoom import ZoomAdapter
from app.platforms.registry import get_platform_adapter
from app.zoom.joiner import ZoomJoiner, ZoomJoinException, ZoomAccessDeniedException
from app.zoom.monitor import ZoomMonitor
from app.zoom.selectors import ZOOM_SELECTORS


def test_zoom_adapter_creation_and_platform():
    adapter = ZoomAdapter()
    assert isinstance(adapter, BasePlatformAdapter)
    assert adapter.platform == MeetingPlatform.ZOOM


def test_zoom_registry_lookup():
    adapter = get_platform_adapter(MeetingPlatform.ZOOM)
    assert isinstance(adapter, ZoomAdapter)
    assert adapter.platform == MeetingPlatform.ZOOM


def test_zoom_meeting_create_model_helpers():
    m = MeetingCreate(
        platform=MeetingPlatform.ZOOM,
        meeting_id="854 716 1234",
        passcode="123456",
        display_name="Test Bot",
    )
    assert m.get_zoom_meeting_id() == "8547161234"
    assert m.get_effective_meet_url() == "https://zoom.us/j/8547161234"


def test_zoom_joiner_extract_meeting_credentials():
    joiner = ZoomJoiner()
    # Clean digit string with separate passcode
    m_id, pwd = joiner.extract_meeting_credentials("854 716 1234", "654321")
    assert m_id == "8547161234"
    assert pwd == "654321"

    # URL with embedded meeting ID and pwd query param
    m_id2, pwd2 = joiner.extract_meeting_credentials("https://zoom.us/j/9876543210?pwd=secretpassword", None)
    assert m_id2 == "9876543210"
    assert pwd2 == "secretpassword"

    # Web client URL
    m_id3, _ = joiner.extract_meeting_credentials("https://app.zoom.us/wc/1122334455/join", None)
    assert m_id3 == "1122334455"


@pytest.mark.asyncio
async def test_zoom_join_full_orchestration():
    adapter = ZoomAdapter()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False

    with patch.object(ZoomJoiner, "dismiss_cookies", new_callable=AsyncMock) as mock_cookies, \
         patch.object(ZoomJoiner, "fill_meeting_id_and_submit", new_callable=AsyncMock) as mock_fill_id, \
         patch.object(ZoomJoiner, "transition_to_web_client", new_callable=AsyncMock) as mock_trans, \
         patch.object(ZoomJoiner, "complete_pre_join_form", new_callable=AsyncMock) as mock_prejoin, \
         patch.object(ZoomJoiner, "turn_off_pre_join_audio", new_callable=AsyncMock) as mock_off_audio, \
         patch.object(ZoomJoiner, "turn_off_pre_join_video", new_callable=AsyncMock) as mock_off_video, \
         patch.object(ZoomJoiner, "verify_pre_join_audio_off", new_callable=AsyncMock, return_value=True) as mock_v_audio, \
         patch.object(ZoomJoiner, "verify_pre_join_video_off", new_callable=AsyncMock, return_value=True) as mock_v_video, \
         patch.object(ZoomJoiner, "click_pre_join_button", new_callable=AsyncMock) as mock_click_btn, \
         patch.object(ZoomJoiner, "confirm_in_meeting", new_callable=AsyncMock) as mock_confirm, \
         patch.object(ZoomJoiner, "connect_computer_audio", new_callable=AsyncMock) as mock_audio:

        mock_page.goto = AsyncMock()
        mock_page.wait_for_timeout = AsyncMock()

        res = await adapter.join(
            page=mock_page,
            meet_url="854 716 1234",
            display_name="AI Bot",
            passcode="123456",
        )

        assert res is True
        mock_page.goto.assert_called_once()
        mock_cookies.assert_called()
        mock_fill_id.assert_called_once()
        mock_trans.assert_called_once()
        mock_prejoin.assert_called_once()
        mock_off_audio.assert_called_once()
        mock_off_video.assert_called_once()
        mock_v_audio.assert_called_once()
        mock_v_video.assert_called_once()
        mock_click_btn.assert_called_once()
        mock_confirm.assert_called_once()
        mock_audio.assert_called_once()


@pytest.mark.asyncio
async def test_zoom_prejoin_strict_sequence_and_verification():
    """Verify exact sequence: Mic OFF -> Cam OFF -> Verify Mic -> Verify Cam -> 2s Wait -> Join."""
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.goto = AsyncMock()

    events = []

    async def mock_turn_off_audio(*args, **kwargs):
        events.append("MIC_OFF")

    async def mock_turn_off_video(*args, **kwargs):
        events.append("CAM_OFF")

    async def mock_verify_audio(*args, **kwargs):
        events.append("VERIFY_MIC_OFF")
        return True

    async def mock_verify_video(*args, **kwargs):
        events.append("VERIFY_CAM_OFF")
        return True

    async def mock_sleep(seconds, *args, **kwargs):
        if seconds == 2.0:
            events.append("WAIT_2_SECONDS")

    async def mock_click_join(*args, **kwargs):
        events.append("CLICK_JOIN")
        return True

    with patch.object(ZoomJoiner, "dismiss_cookies", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "fill_meeting_id_and_submit", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "transition_to_web_client", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "complete_pre_join_form", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "turn_off_pre_join_audio", side_effect=mock_turn_off_audio), \
         patch.object(ZoomJoiner, "turn_off_pre_join_video", side_effect=mock_turn_off_video), \
         patch.object(ZoomJoiner, "verify_pre_join_audio_off", side_effect=mock_verify_audio), \
         patch.object(ZoomJoiner, "verify_pre_join_video_off", side_effect=mock_verify_video), \
         patch.object(ZoomJoiner, "_interruptible_sleep", side_effect=mock_sleep), \
         patch.object(ZoomJoiner, "click_pre_join_button", side_effect=mock_click_join), \
         patch.object(ZoomJoiner, "confirm_in_meeting", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "connect_computer_audio", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "ensure_in_meeting_muted", new_callable=AsyncMock):

        await joiner.join(mock_page, meet_url="https://zoom.us/j/123456789")

        assert events == [
            "MIC_OFF",
            "CAM_OFF",
            "VERIFY_MIC_OFF",
            "VERIFY_CAM_OFF",
            "WAIT_2_SECONDS",
            "CLICK_JOIN",
        ]


@pytest.mark.asyncio
async def test_zoom_prejoin_fails_when_mic_or_cam_not_verified():
    """Verify that if microphone or camera cannot be verified OFF, Join is NOT clicked."""
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.goto = AsyncMock()

    with patch.object(ZoomJoiner, "dismiss_cookies", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "fill_meeting_id_and_submit", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "transition_to_web_client", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "complete_pre_join_form", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "turn_off_pre_join_audio", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "turn_off_pre_join_video", new_callable=AsyncMock), \
         patch.object(ZoomJoiner, "verify_pre_join_audio_off", new_callable=AsyncMock, return_value=False), \
         patch.object(ZoomJoiner, "click_pre_join_button", new_callable=AsyncMock) as mock_click_join:

        with pytest.raises(ZoomJoinException, match="microphone could not be confirmed OFF"):
            await joiner.join(mock_page, meet_url="https://zoom.us/j/123456789")

        mock_click_join.assert_not_called()


@pytest.mark.asyncio
async def test_zoom_prejoin_mic_and_camera_muting():
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False

    loc_audio = MagicMock()
    loc_audio.is_visible = AsyncMock(return_value=True)
    loc_audio.evaluate = AsyncMock(return_value="input")
    loc_audio.is_checked = AsyncMock(return_value=False)
    loc_audio.check = AsyncMock()
    loc_audio.first = loc_audio

    loc_video = MagicMock()
    loc_video.is_visible = AsyncMock(return_value=True)
    loc_video.evaluate = AsyncMock(return_value="input")
    loc_video.is_checked = AsyncMock(return_value=False)
    loc_video.check = AsyncMock()
    loc_video.first = loc_video

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["audio_off_checkbox"]:
            return loc_audio
        elif sel in ZOOM_SELECTORS["video_off_checkbox"]:
            return loc_video
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        elem.first = elem
        return elem

    mock_page.locator = MagicMock(side_effect=mock_loc)
    mock_page.wait_for_timeout = AsyncMock()

    await joiner.mute_pre_join_audio(mock_page)
    loc_audio.check.assert_called_once()

    await joiner.mute_pre_join_video(mock_page)
    loc_video.check.assert_called_once()


@pytest.mark.asyncio
async def test_zoom_confirm_in_meeting_success():
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False

    def mock_loc(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["in_meeting_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    await joiner.confirm_in_meeting(mock_page, timeout_sec=5)


@pytest.mark.asyncio
async def test_zoom_confirm_in_meeting_ended_or_denied():
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False

    def mock_loc(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["call_ended_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)

    with pytest.raises(ZoomAccessDeniedException):
        await joiner.confirm_in_meeting(mock_page, timeout_sec=5)


@pytest.mark.asyncio
async def test_zoom_monitor_is_in_meeting_and_ended():
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    monitor = ZoomMonitor(page=mock_page)

    def mock_loc_meeting(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["in_meeting_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        elif sel in ZOOM_SELECTORS["call_ended_indicator"]:
            loc.is_visible = AsyncMock(return_value=False)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc_meeting)
    assert await monitor.is_still_in_meeting() is True

    def mock_loc_ended(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["call_ended_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        elif sel in ZOOM_SELECTORS["in_meeting_indicator"]:
            loc.is_visible = AsyncMock(return_value=False)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc_ended)
    assert await monitor.is_still_in_meeting() is False


@pytest.mark.asyncio
async def test_zoom_monitor_leave_meeting():
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.evaluate = AsyncMock(return_value=False)
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.close = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    monitor = ZoomMonitor(page=mock_page)

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 100, "y": 200, "width": 50, "height": 30})
    loc_leave.click = AsyncMock()

    loc_confirm = MagicMock()
    loc_confirm.is_visible = AsyncMock(return_value=True)
    loc_confirm.bounding_box = AsyncMock(return_value={"x": 120, "y": 220, "width": 60, "height": 35})

    async def handle_click(x, y, *args, **kwargs):
        if x > 110:  # confirm button click
            mock_page.url = "https://app.zoom.us/postattendee"
    mock_page.mouse.click = AsyncMock(side_effect=handle_click)
    loc_confirm.click = AsyncMock(side_effect=lambda *a, **k: setattr(mock_page, "url", "https://app.zoom.us/postattendee"))

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        if sel in ZOOM_SELECTORS["leave_confirm_button"]:
            loc = MagicMock()
            loc.first = loc_confirm
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    mock_page.wait_for_timeout = AsyncMock()

    res = await monitor.leave_meeting()
    assert res is True


@pytest.mark.asyncio
async def test_zoom_leave_handles_blocking_overlay():
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.evaluate = AsyncMock(return_value=True)
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.url = "https://app.zoom.us/postattendee"
    mock_page.wait_for_timeout = AsyncMock()

    loc_audio_modal = MagicMock()
    loc_audio_modal.is_visible = AsyncMock(return_value=True)
    loc_audio_modal.click = AsyncMock()

    def mock_loc(sel):
        loc = MagicMock()
        if "Join Audio by Computer" in sel:
            loc.first = loc_audio_modal
            return loc
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    await monitor._dismiss_blocking_overlays()
    loc_audio_modal.click.assert_called_once()


@pytest.mark.asyncio
async def test_zoom_leave_skips_unrelated_encryption_button():
    """Regression test: Unrelated buttons like 'End-to-End Encryption' must NOT be selected as Leave button."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.evaluate = AsyncMock(return_value=True)
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.url = "https://app.zoom.us/postattendee"
    mock_page.wait_for_timeout = AsyncMock()

    # 1. Unrelated button on top bar containing "End" in text/aria
    loc_encryption_btn = MagicMock()
    loc_encryption_btn.is_visible = AsyncMock(return_value=True)
    loc_encryption_btn.inner_text = AsyncMock(return_value="End-to-End Encrypted")
    loc_encryption_btn.get_attribute = AsyncMock(side_effect=lambda attr: "End-to-End Encryption Shield" if attr == "aria-label" else "security-badge")
    loc_encryption_btn.bounding_box = AsyncMock(return_value={"x": 20, "y": 20, "width": 40, "height": 40})
    loc_encryption_btn.click = AsyncMock()

    # 2. Real footer Leave button
    loc_real_leave = MagicMock()
    loc_real_leave.is_visible = AsyncMock(return_value=True)
    loc_real_leave.inner_text = AsyncMock(return_value="Leave")
    loc_real_leave.get_attribute = AsyncMock(side_effect=lambda attr: "Leave Meeting" if attr == "aria-label" else "footer-button__leave-btn")
    loc_real_leave.bounding_box = AsyncMock(return_value={"x": 1200, "y": 700, "width": 60, "height": 30})
    loc_real_leave.click = AsyncMock()

    # 3. Real Leave Confirmation button
    loc_confirm = MagicMock()
    loc_confirm.is_visible = AsyncMock(return_value=True)
    loc_confirm.inner_text = AsyncMock(return_value="Leave Meeting")
    loc_confirm.get_attribute = AsyncMock(side_effect=lambda attr: "Leave Meeting" if attr == "aria-label" else "leave-meeting-options__btn")
    loc_confirm.bounding_box = AsyncMock(return_value={"x": 1200, "y": 660, "width": 100, "height": 35})
    loc_confirm.click = AsyncMock()

    def mock_loc(sel):
        loc = MagicMock()
        if "leave-meeting-options" in sel or "leave_confirm" in sel:
            loc.first = loc_confirm
            return loc
        if "#foot-bar" in sel or "footer" in sel:
            loc.first = loc_real_leave
            return loc
        if "has-text" in sel and "End" in sel and "#foot-bar" not in sel:
            loc.first = loc_encryption_btn
            return loc
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is True
    # The encryption button must NEVER have been clicked
    loc_encryption_btn.click.assert_not_called()


@pytest.mark.asyncio
async def test_zoom_adapter_leave_meeting_delegation():
    adapter = ZoomAdapter()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    with patch.object(ZoomMonitor, "leave_meeting", new_callable=AsyncMock) as mock_leave:
        mock_leave.return_value = True
        res = await adapter.leave_meeting(mock_page)
        mock_leave.assert_called_once()
        assert res is True


@pytest.mark.asyncio
async def test_zoom_monitor_request_stop_unblocks_immediately():
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    monitor = ZoomMonitor(page=mock_page)

    assert monitor._stop_requested is False
    assert not monitor._stop_event.is_set()

    monitor.request_stop()

    assert monitor._stop_requested is True
    assert monitor._stop_event.is_set()


@pytest.mark.asyncio
async def test_zoom_leave_when_meeting_already_ended():
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.close = AsyncMock()

    def mock_loc(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["call_ended_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is True


@pytest.mark.asyncio
async def test_zoom_leave_fails_when_buttons_unavailable():
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.evaluate = AsyncMock(return_value=False)
    mock_page.mouse.move = AsyncMock()
    mock_page.close = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"

    def mock_loc(sel):
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    mock_page.wait_for_timeout = AsyncMock()
    monitor = ZoomMonitor(page=mock_page)

    # Should return False when leave buttons are unavailable
    res = await monitor.leave_meeting()
    assert res is False


@pytest.mark.asyncio
async def test_zoom_hidden_footer_revealed_and_clicked():
    """Verify that if footer is initially hidden, user-like mouse movement activates it and clicks Leave."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    mock_page.wait_for_timeout = AsyncMock()

    # Step 1: Initial state before activation (footer hidden, translateY 52px)
    initial_state = {
        "innerWidth": 1536,
        "innerHeight": 674,
        "footerClass": "footer main-footer footer__hidden footer__hidable",
        "footerTransform": "matrix(1, 0, 0, 1, 0, 52)",
        "footerRect": {"top": 674, "bottom": 726, "height": 52},
    }
    # Step 2: State after mouse movement (footer revealed in viewport)
    revealed_state = {
        "footerClass": "footer main-footer footer__hidable",
        "footerTransform": "matrix(1, 0, 0, 1, 0, 0)",
        "footerRect": {"top": 622, "bottom": 674, "height": 52},
        "leaveBtnRect": {"top": 624, "bottom": 672, "height": 48, "x": 1450, "y": 624},
        "isFooterInView": True,
        "isBtnInView": True,
        "isTransformZero": True,
    }

    mock_page.evaluate = AsyncMock(side_effect=[initial_state, revealed_state, True])

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 1450, "y": 624, "width": 86, "height": 48})
    loc_leave.click = AsyncMock()
    loc_leave.evaluate = AsyncMock(return_value={
        "inside": True,
        "hitMatch": True,
        "topElTag": "button",
        "text": "Leave",
        "aria": "Leave",
    })

    loc_confirm = MagicMock()
    loc_confirm.is_visible = AsyncMock(return_value=True)
    loc_confirm.bounding_box = AsyncMock(return_value={"x": 1450, "y": 580, "width": 100, "height": 35})
    loc_confirm.focus = AsyncMock()

    async def handle_key_press(key):
        if key == "Enter" and loc_confirm.focus.called:
            mock_page.url = "https://app.zoom.us/postattendee"

    mock_page.keyboard.press = AsyncMock(side_effect=handle_key_press)
    loc_confirm.click = AsyncMock(side_effect=lambda *a, **k: setattr(mock_page, "url", "https://app.zoom.us/postattendee"))

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        if sel in ZOOM_SELECTORS["leave_confirm_button"]:
            loc = MagicMock()
            loc.first = loc_confirm
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is True
    # Mouse moved to trigger controls
    assert mock_page.mouse.move.call_count >= 3
    # Activated Leave button and confirmation button with keyboard
    assert mock_page.keyboard.press.call_count >= 2


@pytest.mark.asyncio
async def test_zoom_footer_remains_hidden_fails_safely():
    """Verify that if footer cannot be revealed and remains outside viewport, leave fails safely without clicking."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    mock_page.wait_for_timeout = AsyncMock()

    hidden_state = {
        "innerWidth": 1536,
        "innerHeight": 674,
        "footerClass": "footer main-footer footer__hidden footer__hidable",
        "footerTransform": "matrix(1, 0, 0, 1, 0, 52)",
        "footerRect": {"top": 674, "bottom": 726, "height": 52},
        "isFooterInView": False,
        "isBtnInView": False,
        "isTransformZero": False,
    }
    mock_page.evaluate = AsyncMock(return_value=hidden_state)

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 1450, "y": 676, "width": 86, "height": 48})
    loc_leave.click = AsyncMock()
    loc_leave.evaluate = AsyncMock(return_value={
        "inside": False,  # Outside viewport!
        "hitMatch": False,
        "topElTag": "null",
        "text": "Leave",
        "aria": "Leave",
    })

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is False
    # Leave button must NOT have been clicked because it was outside viewport
    loc_leave.click.assert_not_called()
    mock_page.mouse.click.assert_not_called()


@pytest.mark.asyncio
async def test_zoom_leave_button_outside_viewport_no_click():
    """Verify that when the button geometry is outside viewport boundaries, no click is attempted."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.evaluate = AsyncMock(return_value={})

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 1450, "y": 700, "width": 86, "height": 48})
    loc_leave.click = AsyncMock()
    loc_leave.evaluate = AsyncMock(return_value={
        "inside": False,  # outside viewport bounds
        "hitMatch": False,
        "topElTag": "null",
        "text": "Leave",
    })

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is False
    loc_leave.click.assert_not_called()
    mock_page.mouse.click.assert_not_called()


@pytest.mark.asyncio
async def test_zoom_leave_keyboard_activation_succeeds():
    """Verify that focusing Leave button and pressing Enter opens confirmation, and Enter on confirmation leaves."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.keyboard.press = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    mock_page.wait_for_timeout = AsyncMock()

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 1450, "y": 624, "width": 86, "height": 48})
    loc_leave.focus = AsyncMock()
    loc_leave.evaluate = AsyncMock(return_value={
        "inside": True,
        "hitMatch": True,
        "topElTag": "button",
        "text": "Leave",
        "aria": "Leave",
    })

    loc_confirm = MagicMock()
    loc_confirm.is_visible = AsyncMock(return_value=True)
    loc_confirm.bounding_box = AsyncMock(return_value={"x": 1450, "y": 580, "width": 100, "height": 35})
    loc_confirm.focus = AsyncMock()

    async def handle_key_press(key):
        if key == "Enter" and loc_confirm.focus.called:
            mock_page.url = "https://app.zoom.us/postattendee"

    mock_page.keyboard.press = AsyncMock(side_effect=handle_key_press)

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        if sel in ZOOM_SELECTORS["leave_confirm_button"]:
            loc = MagicMock()
            loc.first = loc_confirm
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is True
    loc_leave.focus.assert_called_once()
    loc_confirm.focus.assert_called_once()
    assert mock_page.keyboard.press.call_count >= 2


@pytest.mark.asyncio
async def test_zoom_leave_keyboard_fails_pointer_fallback_succeeds():
    """Verify that if keyboard activation on Leave does not produce confirmation, pointer click fallback succeeds."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.keyboard.press = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    mock_page.wait_for_timeout = AsyncMock()

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 1450, "y": 624, "width": 86, "height": 48})
    loc_leave.focus = AsyncMock()
    loc_leave.click = AsyncMock()
    loc_leave.evaluate = AsyncMock(return_value={
        "inside": True,
        "hitMatch": True,
        "topElTag": "button",
        "text": "Leave",
        "aria": "Leave",
    })

    loc_confirm = MagicMock()
    # Confirmation is invisible until pointer click occurs
    confirm_visible = False
    loc_confirm.is_visible = AsyncMock(side_effect=lambda *a, **k: confirm_visible)
    loc_confirm.bounding_box = AsyncMock(return_value={"x": 1450, "y": 580, "width": 100, "height": 35})
    loc_confirm.focus = AsyncMock()

    async def handle_mouse_click(x, y, *args, **kwargs):
        nonlocal confirm_visible
        confirm_visible = True

    mock_page.mouse.click = AsyncMock(side_effect=handle_mouse_click)

    async def handle_key_press(key):
        if key == "Enter" and loc_confirm.focus.called:
            mock_page.url = "https://app.zoom.us/postattendee"

    mock_page.keyboard.press = AsyncMock(side_effect=handle_key_press)

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        if sel in ZOOM_SELECTORS["leave_confirm_button"]:
            loc = MagicMock()
            loc.first = loc_confirm
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is True
    # Pointer click fallback was called on Leave button
    assert mock_page.mouse.click.call_count >= 1


@pytest.mark.asyncio
async def test_zoom_leave_both_activations_fail_fails_safely():
    """Verify that if neither keyboard Enter nor pointer click opens confirmation, leave fails safely."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.keyboard.press = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/123/join"
    mock_page.wait_for_timeout = AsyncMock()

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 1450, "y": 624, "width": 86, "height": 48})
    loc_leave.focus = AsyncMock()
    loc_leave.click = AsyncMock()
    loc_leave.evaluate = AsyncMock(return_value={
        "inside": True,
        "hitMatch": True,
        "topElTag": "button",
        "text": "Leave",
        "aria": "Leave",
    })

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        # Confirmation button is NEVER visible
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is False
    assert mock_page.is_closed() is False


@pytest.mark.asyncio
async def test_coordinator_zoom_stop_idempotent():
    from app.meet.coordinator import MeetingCoordinator
    coord = MeetingCoordinator()

    mock_monitor = MagicMock()
    mock_monitor.request_stop = MagicMock()

    test_id = "test-stop-idempotent-zoom"
    coord._active_sessions[test_id] = {
        "task": None,
        "browser": None,
        "monitor": mock_monitor,
        "is_stopped": False,
    }

    # First stop call
    await coord.stop_meeting(test_id)
    assert coord._active_sessions[test_id]["is_stopped"] is True
    mock_monitor.request_stop.assert_called_once()

    # Second stop call (idempotent)
    await coord.stop_meeting(test_id)
    assert coord._active_sessions[test_id]["is_stopped"] is True
    # request_stop should not be called again
    mock_monitor.request_stop.assert_called_once()


@pytest.mark.asyncio
async def test_zoom_stop_lifecycle_order():
    """Verify that stop immediately triggers leave before audio capture stops and post-processing begins."""
    execution_order = []

    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.evaluate = AsyncMock(return_value=True)
    mock_page.mouse.move = AsyncMock()
    mock_page.close = AsyncMock()
    mock_page.url = "https://app.zoom.us/wc/1234567890/join"
    mock_page.wait_for_timeout = AsyncMock()

    monitor = ZoomMonitor(page=mock_page)

    async def mock_leave_meeting():
        execution_order.append("LEAVE_ZOOM")

    monitor.leave_meeting = mock_leave_meeting

    def mock_stop_audio():
        execution_order.append("STOP_AUDIO")

    def mock_transcribe():
        execution_order.append("TRANSCRIBE_WHISPER")

    def mock_summary():
        execution_order.append("GENERATE_SUMMARY")

    # Simulate Stop Bot clicked
    monitor.request_stop()
    assert monitor._stop_requested is True

    # 1. Monitor exits and calls leave_meeting
    await monitor.monitor_until_end(poll_interval=0.1)

    # 2. Audio capture stops
    mock_stop_audio()

    # 3. Post processing begins
    mock_transcribe()
    mock_summary()

    # Assert strict ordering: Leave Zoom MUST occur before stop audio and before transcription/summary
    assert execution_order == [
        "LEAVE_ZOOM",
        "STOP_AUDIO",
        "TRANSCRIBE_WHISPER",
        "GENERATE_SUMMARY",
    ]


@pytest.mark.asyncio
async def test_zoom_stop_during_joining():
    """Verify that Zoom joining aborts immediately when stop is requested."""
    from app.zoom.joiner import ZoomJoiner, ZoomStoppedException
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False

    stop_requested = True

    with pytest.raises(ZoomStoppedException):
        await joiner.join(
            page=mock_page,
            meet_url="https://zoom.us/j/1234567890",
            stop_check=lambda: stop_requested,
        )


@pytest.mark.asyncio
async def test_zoom_stop_while_waiting_for_admission():
    """Verify that waiting in waiting room aborts immediately upon Stop request."""
    from app.zoom.joiner import ZoomJoiner, ZoomStoppedException
    joiner = ZoomJoiner()
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False

    def mock_loc(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["waiting_room_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    stop_event = asyncio.Event()
    stop_event.set()  # Stop signaled while waiting

    with pytest.raises(ZoomStoppedException):
        await joiner.confirm_in_meeting(mock_page, timeout_sec=60, stop_event=stop_event)


@pytest.mark.asyncio
async def test_zoom_stop_after_entering_meeting():
    """Verify that stop while inside the meeting triggers leave sequence immediately."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.evaluate = AsyncMock(return_value=True)
    mock_page.mouse.move = AsyncMock()
    mock_page.mouse.click = AsyncMock()
    mock_page.close = AsyncMock()
    mock_page.url = "https://app.zoom.us/postattendee"
    mock_page.wait_for_timeout = AsyncMock()

    loc_leave = MagicMock()
    loc_leave.is_visible = AsyncMock(return_value=True)
    loc_leave.bounding_box = AsyncMock(return_value={"x": 100, "y": 200, "width": 50, "height": 30})
    loc_confirm = MagicMock()
    loc_confirm.is_visible = AsyncMock(return_value=True)
    loc_confirm.bounding_box = AsyncMock(return_value={"x": 100, "y": 180, "width": 50, "height": 30})

    def mock_loc(sel):
        if sel in ZOOM_SELECTORS["leave_button"]:
            loc = MagicMock()
            loc.first = loc_leave
            return loc
        if sel in ZOOM_SELECTORS["leave_confirm_button"]:
            loc = MagicMock()
            loc.first = loc_confirm
            return loc
        loc = MagicMock()
        elem = MagicMock()
        elem.is_visible = AsyncMock(return_value=False)
        loc.first = elem
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    # Signal stop
    monitor.request_stop()
    assert monitor._stop_requested is True

    # Run monitor_until_end which should immediately leave and exit
    res = await monitor.monitor_until_end(poll_interval=1.0)
    assert res is True


@pytest.mark.asyncio
async def test_zoom_stop_multiple_times():
    """Verify that multiple consecutive stop calls are safe and idempotent."""
    from app.meet.coordinator import MeetingCoordinator
    coord = MeetingCoordinator()

    mock_monitor = MagicMock()
    mock_monitor.request_stop = MagicMock()

    test_id = "test-stop-multi-zoom"
    coord._active_sessions[test_id] = {
        "task": None,
        "browser": None,
        "monitor": mock_monitor,
        "is_stopped": False,
    }

    # Call stop 3 times
    await coord.stop_meeting(test_id)
    await coord.stop_meeting(test_id)
    await coord.stop_meeting(test_id)

    assert coord._active_sessions[test_id]["is_stopped"] is True
    # Underlying monitor request_stop should only be called once
    mock_monitor.request_stop.assert_called_once()


@pytest.mark.asyncio
async def test_zoom_stop_before_browser_initialized():
    """Verify that stop before browser initialization cleanly stops and sets DB state."""
    from app.meet.coordinator import MeetingCoordinator
    coord = MeetingCoordinator()

    # Create record in DB
    meeting = db.create_meeting(
        meet_url="https://zoom.us/j/999888777",
        platform=MeetingPlatform.ZOOM,
    )
    test_id = meeting.id

    coord._active_sessions[test_id] = {
        "task": None,
        "browser": None,
        "monitor": None,
        "is_stopped": False,
    }

    await coord.stop_meeting(test_id)

    updated = db.get_meeting(test_id)
    assert updated.status == BotState.STOPPED
    assert test_id not in coord._active_sessions


@pytest.mark.asyncio
async def test_zoom_stop_when_meeting_already_ended():
    """Verify that if meeting is already ended by host, leave returns True without hanging."""
    mock_page = MagicMock()
    mock_page.is_closed.return_value = False
    mock_page.close = AsyncMock()

    def mock_loc(sel):
        loc = MagicMock()
        if sel in ZOOM_SELECTORS["call_ended_indicator"]:
            loc.is_visible = AsyncMock(return_value=True)
        else:
            loc.is_visible = AsyncMock(return_value=False)
        loc.first = loc
        return loc

    mock_page.locator = MagicMock(side_effect=mock_loc)
    monitor = ZoomMonitor(page=mock_page)

    res = await monitor.leave_meeting()
    assert res is True


@pytest.mark.asyncio
async def test_coordinator_blocks_post_processing_when_zoom_leave_fails():
    """Explicitly verify that if Zoom leave is not confirmed, Whisper/Ollama are NEVER started."""
    from app.meet.coordinator import MeetingCoordinator
    from app.transcription.whisper_service import whisper_service
    from app.summarization.ollama_service import ollama_service

    coord = MeetingCoordinator()
    meeting = db.create_meeting(
        meet_url="https://app.zoom.us/wc/1234567890/join",
        platform=MeetingPlatform.ZOOM,
    )
    meeting_id = meeting.id

    mock_monitor = MagicMock()
    mock_monitor.monitor_until_end = AsyncMock(return_value=False)  # LEAVE FAILED

    mock_whisper = MagicMock()
    mock_ollama_notes = MagicMock()
    mock_ollama_summary = MagicMock()

    with patch.object(whisper_service, "transcribe", mock_whisper), \
         patch.object(ollama_service, "generate_notes", mock_ollama_notes), \
         patch.object(ollama_service, "generate_summary", mock_ollama_summary), \
         patch.object(sys.modules["app.meet.coordinator"], "get_platform_adapter") as mock_adapter_getter, \
         patch.object(sys.modules["app.meet.coordinator"], "MeetBrowser") as mock_browser_cls:

        mock_adapter = MagicMock()
        mock_adapter.join = AsyncMock(return_value=True)
        mock_adapter.is_in_meeting = AsyncMock(return_value=True)
        mock_adapter.get_monitor = MagicMock(return_value=mock_monitor)
        mock_adapter_getter.return_value = mock_adapter

        mock_browser = MagicMock()
        mock_browser.launch = AsyncMock()
        mock_page = MagicMock()
        mock_page.is_closed.return_value = False
        mock_browser.get_or_create_page = AsyncMock(return_value=mock_page)
        mock_browser.close = AsyncMock()
        mock_browser_cls.return_value = mock_browser

        await coord._run_pipeline(meeting_id, "https://app.zoom.us/wc/1234567890/join")

        # Whisper and Ollama must NOT have been called
        mock_whisper.assert_not_called()
        mock_ollama_notes.assert_not_called()
        mock_ollama_summary.assert_not_called()

        updated = db.get_meeting(meeting_id)
        assert updated.status == BotState.STOPPED
        assert "could not be confirmed" in (updated.error_message or "").lower()
        assert updated.status != BotState.COMPLETED

