"""Tests for Microsoft Teams Web Client integration (Phase 1: Join Flow & Phase 2: Stop/Leave Flow)."""
import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.database import db, BotState
from app.database.models import MeetingPlatform
from app.platforms.base import BasePlatformAdapter
from app.platforms.detector import detect_platform
from app.platforms.registry import get_platform_adapter
from app.platforms.teams import TeamsAdapter
from app.teams.joiner import (
    TeamsJoiner,
    TeamsJoinException,
    TeamsAccessDeniedException,
    TeamsStoppedException,
)
from app.teams.monitor import TeamsMonitor
from app.teams.selectors import TEAMS_SELECTORS


def _create_mock_page(url: str = "https://teams.microsoft.com/l/meetup-join/123"):
    page = MagicMock()
    page.url = url
    page.is_closed = MagicMock(return_value=False)
    page.goto = AsyncMock()
    page.evaluate = AsyncMock(return_value=True)
    page.wait_for_timeout = AsyncMock()
    page.keyboard = MagicMock()
    page.keyboard.press = AsyncMock()
    page.mouse = MagicMock()
    page.mouse.move = AsyncMock()
    page.add_init_script = AsyncMock()
    page.bring_to_front = AsyncMock()
    default_hidden = _create_mock_locator(is_visible=False)
    page.get_by_placeholder = MagicMock(return_value=default_hidden)
    page.get_by_role = MagicMock(return_value=default_hidden)
    return page


def _create_mock_locator(is_visible=True, is_disabled=False, text="", aria_checked=None, aria_label="", input_value="", data_tid=""):
    loc = MagicMock()
    loc.is_visible = AsyncMock(return_value=is_visible)
    loc.is_disabled = AsyncMock(return_value=is_disabled)
    loc.text_content = AsyncMock(return_value=text)
    loc.get_attribute = AsyncMock(side_effect=lambda attr: aria_checked if attr == "aria-checked" else (aria_label if attr == "aria-label" else (data_tid if attr == "data-tid" else None)))
    
    current_val = {"val": input_value}
    loc.input_value = AsyncMock(side_effect=lambda **kw: current_val["val"])
    async def _mock_fill(val, **kw):
        current_val["val"] = str(val)
    loc.fill = AsyncMock(side_effect=_mock_fill)
    loc.click = AsyncMock()
    loc.dispatch_event = AsyncMock()
    loc.focus = AsyncMock()
    loc.first = loc

    async def _mock_eval(script, *args):
        if "role === 'combobox'" in script and "isSwitchOrBtn" not in script:
            curr_role = ""
            curr_label = ""
            try:
                val_r = loc.get_attribute("role")
                curr_role = (await val_r if asyncio.iscoroutine(val_r) or hasattr(val_r, "__await__") else val_r) or ""
                val_l = loc.get_attribute("aria-label")
                curr_label = (await val_l if asyncio.iscoroutine(val_l) or hasattr(val_l, "__await__") else val_l) or ""
            except Exception:
                pass
            if str(curr_role).lower() in ["combobox", "listbox"] or "device" in str(curr_label).lower() or "settings" in str(curr_label).lower():
                return True
            return False
        if "isSwitchOrBtn" in script:
            curr_role = ""
            try:
                val_r = loc.get_attribute("role")
                curr_role = (await val_r if asyncio.iscoroutine(val_r) or hasattr(val_r, "__await__") else val_r) or ""
            except Exception:
                pass
            if str(curr_role).lower() in ["combobox", "listbox", "radio"]:
                return False
            return True
        curr_checked = aria_checked
        curr_label = aria_label
        curr_tid = data_tid
        try:
            val = loc.get_attribute("aria-checked")
            if asyncio.iscoroutine(val) or hasattr(val, "__await__"):
                curr_checked = await val
            else:
                curr_checked = val
        except Exception:
            pass
        try:
            val = loc.get_attribute("aria-label")
            if asyncio.iscoroutine(val) or hasattr(val, "__await__"):
                curr_label = await val
            else:
                curr_label = val
        except Exception:
            pass
        try:
            val = loc.get_attribute("data-tid")
            if asyncio.iscoroutine(val) or hasattr(val, "__await__"):
                curr_tid = await val
            else:
                curr_tid = val
        except Exception:
            pass
        return {
            "tagName": "button",
            "role": "switch",
            "ariaChecked": curr_checked,
            "ariaPressed": None,
            "dataState": None,
            "dataTid": curr_tid,
            "isChecked": None,
            "className": "fui-Switch",
            "ariaLabel": curr_label or "",
            "title": "",
            "text": text,
            "disabled": is_disabled,
            "enabled": not is_disabled,
            "visible": is_visible,
            "boundingBox": {"x": 100, "y": 100, "width": 40, "height": 20},
            "outerHTML": f"<button role='switch' aria-checked='{curr_checked}' data-tid='{curr_tid}'>{text}</button>",
            "rowContext": text,
        }
    loc.evaluate = AsyncMock(side_effect=_mock_eval)
    return loc


# ============================================================================
# Phase 1: Adapter & Join Flow Tests
# ============================================================================

def test_teams_adapter_creation_and_platform():
    adapter = TeamsAdapter()
    assert isinstance(adapter, BasePlatformAdapter)
    assert adapter.platform == MeetingPlatform.TEAMS


def test_teams_registry_lookup():
    adapter = get_platform_adapter(MeetingPlatform.TEAMS)
    assert isinstance(adapter, TeamsAdapter)
    assert adapter.platform == MeetingPlatform.TEAMS


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://teams.microsoft.com/l/meetup-join/19%3ameeting_xyz", MeetingPlatform.TEAMS),
        ("https://teams.live.com/meet/987654321", MeetingPlatform.TEAMS),
        ("http://teams.microsoft.com/dl/launcher/launcher.html?url=...", MeetingPlatform.TEAMS),
        ("https://subdomain.teams.microsoft.com/l/meetup-join/...", MeetingPlatform.TEAMS),
    ],
)
def test_teams_url_detection(url, expected):
    assert detect_platform(url) == expected


@pytest.mark.asyncio
async def test_teams_web_launcher_continue_on_browser():
    """Verify non-blocking activation of 'Continue on this browser' exactly once."""
    mock_page = _create_mock_page()
    mock_btn = _create_mock_locator(is_visible=True)
    mock_prejoin = _create_mock_locator(is_visible=False)

    def locator_router(selector):
        if selector in TEAMS_SELECTORS["web_launcher_buttons"]:
            return mock_btn
        return mock_prejoin

    mock_page.locator = MagicMock(side_effect=locator_router)

    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        await joiner._handle_web_launcher(mock_page)

    # Exactly one non-blocking activation (dispatch_event or click)
    total_activations = mock_btn.dispatch_event.await_count + mock_btn.click.await_count
    assert total_activations == 1
    # If dispatch_event was used, no fallback click occurred
    if mock_btn.dispatch_event.await_count == 1:
        mock_btn.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_teams_web_launcher_dismisses_protocol_popup():
    """Verify Escape key is sent to dismiss native external protocol dialog."""
    mock_page = _create_mock_page()
    mock_btn = _create_mock_locator(is_visible=True)
    mock_prejoin = _create_mock_locator(is_visible=False)

    def locator_router(selector):
        if selector in TEAMS_SELECTORS["web_launcher_buttons"]:
            return mock_btn
        return mock_prejoin

    mock_page.locator = MagicMock(side_effect=locator_router)

    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        await joiner._handle_web_launcher(mock_page)

    mock_page.keyboard.press.assert_any_await("Escape")


@pytest.mark.asyncio
async def test_teams_web_launcher_bypasses_if_prejoin_already_visible():
    """Verify bypassing launcher click when prejoin element is already present."""
    mock_page = _create_mock_page()
    # Prejoin input is visible, launcher button is not clicked
    mock_prejoin = _create_mock_locator(is_visible=True)
    mock_launcher_btn = _create_mock_locator(is_visible=False)

    def locator_router(selector):
        if selector in TEAMS_SELECTORS["prejoin_display_name_inputs"]:
            return mock_prejoin
        return mock_launcher_btn

    mock_page.locator = MagicMock(side_effect=locator_router)

    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        await joiner._handle_web_launcher(mock_page)

    mock_launcher_btn.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_teams_web_launcher_role_based_fallback():
    """Verify fallback to role-based locator when specific CSS selectors fail."""
    mock_page = _create_mock_page()
    mock_fallback_btn = _create_mock_locator(is_visible=True, text="Continue on this browser")
    mock_hidden = _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(return_value=mock_hidden)
    mock_page.get_by_role = MagicMock(return_value=MagicMock(first=mock_fallback_btn))

    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        await joiner._handle_web_launcher(mock_page)

    assert mock_fallback_btn.dispatch_event.await_count + mock_fallback_btn.click.await_count == 1


def test_teams_browser_configures_protocol_handler_preferences(tmp_path):
    """Verify Chrome profile preferences are configured to suppress ms-teams dialogs."""
    import json
    from app.meet.browser import _configure_protocol_handler_prefs

    profile_dir = tmp_path / "browser_profile_test"
    _configure_protocol_handler_prefs(profile_dir)

    pref_file = profile_dir / "Default" / "Preferences"
    assert pref_file.exists()

    data = json.loads(pref_file.read_text(encoding="utf-8"))
    assert "protocol_handler" in data
    assert data["protocol_handler"]["allowed_origin_protocol_pairs"]["https://teams.microsoft.com"]["msteams"] is False
    assert data["protocol_handler"]["allowed_origin_protocol_pairs"]["https://teams.microsoft.com"]["ms-teams"] is False
    assert data["protocol_handler"]["excluded_schemes"]["msteams"] is True
    assert data["protocol_handler"]["excluded_schemes"]["ms-teams"] is True


@pytest.mark.asyncio
async def test_teams_join_adds_protocol_blocker_init_script():
    """Verify join() injects protocol blocking init script before navigation."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()

    with patch.object(joiner, "_handle_web_launcher", new=AsyncMock()), \
         patch.object(joiner, "_wait_for_prejoin_page", new=AsyncMock()), \
         patch.object(joiner, "_handle_display_name", new=AsyncMock()), \
         patch.object(joiner, "_ensure_mic_cam_off", new=AsyncMock(return_value=True)), \
         patch.object(joiner, "_click_join_button", new=AsyncMock(return_value=True)), \
         patch.object(joiner, "_wait_for_admission_or_meeting", new=AsyncMock(return_value=True)), \
         patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):

        await joiner.join(mock_page, "https://teams.microsoft.com/l/meetup-join/123")

    mock_page.add_init_script.assert_awaited_once()



@pytest.mark.asyncio
async def test_teams_launcher_join_button_does_not_count_as_prejoin():
    """Verify launcher URL with a generic join button is not treated as prejoin and clicks launcher button."""
    mock_page = _create_mock_page(url="https://teams.live.com/dl/launcher/launcher.html?url=%2F_%23%2Fmeet%2F93316399915054")
    mock_launcher_btn = _create_mock_locator(is_visible=True, text="Continue on this browser")
    mock_generic_join = _create_mock_locator(is_visible=True, text="Join meeting")
    mock_hidden = _create_mock_locator(is_visible=False)

    def router(sel):
        if "Continue on this browser" in sel or "joinOnWeb" in sel:
            return mock_launcher_btn
        if "Join meeting" in sel or "Join conversation" in sel:
            return mock_generic_join
        return mock_hidden

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        await joiner._handle_web_launcher(mock_page, timeout_sec=2.0)

    # Must NOT bypass; must activate the launcher button
    assert mock_launcher_btn.dispatch_event.await_count + mock_launcher_btn.click.await_count == 1


@pytest.mark.asyncio
async def test_teams_light_meetings_url_counts_as_prejoin():
    """Verify light-meetings prejoin URL with name input is recognized as prejoin."""
    mock_page = _create_mock_page(url="https://teams.live.com/light-meetings/launch?meetingId=93316399915054")
    mock_input = _create_mock_locator(is_visible=True)
    mock_hidden = _create_mock_locator(is_visible=False)

    def router(sel):
        if "Type your name" in sel:
            return mock_input
        return mock_hidden

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._wait_for_prejoin_page(mock_page, timeout_sec=2.0)

    assert result is True


@pytest.mark.asyncio
async def test_teams_prejoin_wait_rejects_launcher_url():
    """Verify _wait_for_prejoin_page rejects launcher.html and returns False on timeout."""
    mock_page = _create_mock_page(url="https://teams.microsoft.com/dl/launcher/launcher.html")
    mock_generic_elem = _create_mock_locator(is_visible=True)

    mock_page.locator = MagicMock(return_value=mock_generic_elem)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._wait_for_prejoin_page(mock_page, timeout_sec=0.2)

    assert result is False


@pytest.mark.asyncio
async def test_teams_wait_for_prejoin_page_detection():
    """Verify waiting for prejoin screen detection via indicator selector."""
    mock_page = _create_mock_page(url="https://teams.microsoft.com/l/meetup-join/123")
    mock_indicator = _create_mock_locator(is_visible=True)
    mock_hidden = _create_mock_locator(is_visible=False)

    def router(sel):
        if "Microsoft Teams meeting" in sel:
            return mock_indicator
        return mock_hidden

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._wait_for_prejoin_page(mock_page, timeout_sec=2.0)

    assert result is True


@pytest.mark.asyncio
async def test_teams_display_name_entry():
    """Verify entering guest display name on pre-join screen."""
    mock_page = _create_mock_page()
    mock_input = _create_mock_locator(is_visible=True, input_value="")
    mock_page.locator = MagicMock(return_value=mock_input)

    joiner = TeamsJoiner(display_name="Test Bot")
    await joiner._handle_display_name(mock_page, "Test Bot")

    mock_input.fill.assert_awaited_once_with("Test Bot", timeout=2000)


@pytest.mark.asyncio
async def test_teams_display_name_delayed_appearance_polling():
    """Verify _handle_display_name polls and succeeds when name input appears after a short delay."""
    mock_page = _create_mock_page(url="https://teams.live.com/light-meetings/launch?meetingId=123")
    
    attempts = {"count": 0}
    mock_delayed_input = _create_mock_locator(is_visible=True, input_value="")
    
    # First 2 checks return False (DOM not ready), subsequent checks return True
    async def dynamic_is_visible(**kwargs):
        attempts["count"] += 1
        return attempts["count"] >= 3
    
    mock_delayed_input.is_visible = AsyncMock(side_effect=dynamic_is_visible)
    mock_page.locator = MagicMock(return_value=mock_delayed_input)

    joiner = TeamsJoiner(display_name="Guest AI Bot")
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        await joiner._handle_display_name(mock_page, "Guest AI Bot", timeout_sec=5.0)

    assert attempts["count"] >= 3
    mock_delayed_input.fill.assert_awaited_once_with("Guest AI Bot", timeout=2000)
    assert await mock_delayed_input.input_value() == "Guest AI Bot"


@pytest.mark.asyncio
async def test_teams_display_name_placeholder_fallback():
    """Verify finding name input via get_by_placeholder when CSS selectors fail."""
    mock_page = _create_mock_page()
    mock_hidden = _create_mock_locator(is_visible=False)
    mock_ph_input = _create_mock_locator(is_visible=True, input_value="")

    mock_page.locator = MagicMock(return_value=mock_hidden)
    mock_page.get_by_placeholder = MagicMock(return_value=mock_ph_input)

    joiner = TeamsJoiner(display_name="Guest AI Bot")
    await joiner._handle_display_name(mock_page, "Guest AI Bot")

    mock_ph_input.fill.assert_awaited_once_with("Guest AI Bot", timeout=2000)


@pytest.mark.asyncio
async def test_teams_display_name_filled_before_media_controls():
    """Verify that name entry executes before media controls during join flow."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner(display_name="Test Bot")
    call_order = []

    async def fake_handle_name(*args, **kwargs):
        call_order.append("name")

    async def fake_ensure_mic_cam(*args, **kwargs):
        call_order.append("media")
        return True

    with patch.object(joiner, "_handle_web_launcher", new=AsyncMock()), \
         patch.object(joiner, "_wait_for_prejoin_page", new=AsyncMock(return_value=True)), \
         patch.object(joiner, "_handle_display_name", new=AsyncMock(side_effect=fake_handle_name)), \
         patch.object(joiner, "_ensure_mic_cam_off", new=AsyncMock(side_effect=fake_ensure_mic_cam)), \
         patch.object(joiner, "_click_join_button", new=AsyncMock(return_value=True)), \
         patch.object(joiner, "_wait_for_admission_or_meeting", new=AsyncMock(return_value=True)), \
         patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):

        await joiner.join(mock_page, "https://teams.microsoft.com/l/meetup-join/123")

    assert call_order == ["name", "media"]


@pytest.mark.asyncio
async def test_teams_microphone_selector_scoped_to_row():
    """Verify that microphone locator resolves using row-scoped selectors."""
    mock_page = _create_mock_page()
    mock_mic_switch = _create_mock_locator(is_visible=True, text="Microphone Array", aria_checked="false")
    mock_hidden = _create_mock_locator(is_visible=False)

    def router(sel):
        if "Microphone Array" in sel or "Microphone" in sel:
            return mock_mic_switch
        return mock_hidden

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_mic_locator(mock_page)
    assert loc is not None
    assert loc == mock_mic_switch


@pytest.mark.asyncio
async def test_teams_camera_selector_scoped_to_row():
    """Verify that camera locator resolves using row-scoped selectors."""
    mock_page = _create_mock_page()
    mock_cam_switch = _create_mock_locator(is_visible=True, text="Camera", aria_checked="false")
    mock_hidden = _create_mock_locator(is_visible=False)

    def router(sel):
        if "Camera" in sel or "Video" in sel:
            return mock_cam_switch
        return mock_hidden

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_cam_locator(mock_page)
    assert loc is not None
    assert loc == mock_cam_switch


def _is_mic_sel(s: str) -> bool:
    sl = s.lower()
    return "mic" in sl or "mute" in sl or "audio" in sl

def _is_cam_sel(s: str) -> bool:
    sl = s.lower()
    return "cam" in sl or "video" in sl


@pytest.mark.asyncio
async def test_teams_microphone_toggle_on_to_off_and_verify():
    """Verify microphone ON is clicked and verified OFF."""
    mock_page = _create_mock_page()
    mic_state = {"checked": "true"}

    mock_mic = _create_mock_locator(is_visible=True)
    async def mic_click(**kw):
        mic_state["checked"] = "false"
    mock_mic.click = AsyncMock(side_effect=mic_click)
    mock_mic.get_attribute = AsyncMock(side_effect=lambda a: mic_state["checked"] if a == "aria-checked" else None)

    mock_cam = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if _is_mic_sel(sel):
            return mock_mic
        if _is_cam_sel(sel):
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._ensure_mic_cam_off(mock_page)
        assert result is True
        mock_mic.click.assert_awaited_once()


@pytest.mark.asyncio
async def test_teams_camera_toggle_on_to_off_and_verify():
    """Verify camera ON is clicked and verified OFF."""
    mock_page = _create_mock_page()
    cam_state = {"checked": "true"}

    mock_cam = _create_mock_locator(is_visible=True)
    async def cam_click(**kw):
        cam_state["checked"] = "false"
    mock_cam.click = AsyncMock(side_effect=cam_click)
    mock_cam.get_attribute = AsyncMock(side_effect=lambda a: cam_state["checked"] if a == "aria-checked" else None)

    mock_mic = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if _is_mic_sel(sel):
            return mock_mic
        if _is_cam_sel(sel):
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._ensure_mic_cam_off(mock_page)
        assert result is True
        mock_cam.click.assert_awaited_once()


@pytest.mark.asyncio
async def test_teams_failure_to_verify_microphone_blocks_join():
    """Verify failure to verify microphone OFF raises TeamsJoinException."""
    mock_page = _create_mock_page()
    mock_mic = _create_mock_locator(is_visible=True, aria_checked="true")
    mock_cam = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if _is_mic_sel(sel):
            return mock_mic
        if _is_cam_sel(sel):
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        with pytest.raises(TeamsJoinException) as exc:
            await joiner._ensure_mic_cam_off(mock_page)
    assert "mic_off=False" in str(exc.value)


@pytest.mark.asyncio
async def test_teams_microphone_clearly_off_no_click_verified():
    """Verify that when microphone is already OFF, no click is performed and it is verified."""
    mock_page = _create_mock_page()
    mock_mic = _create_mock_locator(is_visible=True, aria_checked="false")
    mock_cam = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if _is_mic_sel(sel):
            return mock_mic
        if _is_cam_sel(sel):
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._ensure_mic_cam_off(mock_page)
        assert result is True
        mock_mic.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_teams_camera_clearly_off_no_click_verified():
    """Verify that when camera is already OFF, no click is performed and it is verified."""
    mock_page = _create_mock_page()
    mock_mic = _create_mock_locator(is_visible=True, aria_checked="false")
    mock_cam = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if _is_mic_sel(sel):
            return mock_mic
        if _is_cam_sel(sel):
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        result = await joiner._ensure_mic_cam_off(mock_page)
        assert result is True
        mock_cam.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_teams_unknown_microphone_state_does_not_click_and_fails_safely():
    """Verify that unknown microphone state does NOT click and fails safely."""
    mock_page = _create_mock_page()
    mock_unknown_mic = _create_mock_locator(is_visible=True, text="", aria_checked=None, aria_label="")
    mock_unknown_mic.evaluate = AsyncMock(return_value={
        "tagName": "div", "role": "", "ariaChecked": None, "ariaPressed": None,
        "dataState": None, "dataTid": "", "isChecked": None, "className": "", "ariaLabel": "", "title": "", "text": "", "disabled": False
    })
    mock_cam = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if _is_mic_sel(sel):
            return mock_unknown_mic
        if _is_cam_sel(sel):
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        with pytest.raises(TeamsJoinException) as exc:
            await joiner._ensure_mic_cam_off(mock_page)

    assert "Unable to determine microphone state" in str(exc.value)
    mock_unknown_mic.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_teams_unknown_camera_state_does_not_click_and_fails_safely():
    """Verify that unknown camera state does NOT click and fails safely."""
    mock_page = _create_mock_page()
    mock_mic = _create_mock_locator(is_visible=True, aria_checked="false")
    mock_unknown_cam = _create_mock_locator(is_visible=True, text="", aria_checked=None, aria_label="")
    mock_unknown_cam.evaluate = AsyncMock(return_value={
        "tagName": "div", "role": "", "ariaChecked": None, "ariaPressed": None,
        "dataState": None, "dataTid": "", "isChecked": None, "className": "", "ariaLabel": "", "title": "", "text": "", "disabled": False
    })

    def router(sel):
        if _is_mic_sel(sel):
            return mock_mic
        if _is_cam_sel(sel):
            return mock_unknown_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        with pytest.raises(TeamsJoinException) as exc:
            await joiner._ensure_mic_cam_off(mock_page)

    assert "Unable to determine camera state" in str(exc.value)
    mock_unknown_cam.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_teams_data_tid_microphone_selector_priority():
    """Verify that Teams-specific data-tid selector has priority for microphone toggle."""
    mock_page = _create_mock_page()
    mock_datatid_btn = _create_mock_locator(is_visible=True, data_tid="toggle-mute", aria_checked="true")
    mock_generic_btn = _create_mock_locator(is_visible=True, text="Microphone", aria_checked="true")

    def router(sel):
        if "toggle-mute" in sel or "prejoin-mic-toggle" in sel:
            return mock_datatid_btn
        if "Microphone" in sel:
            return mock_generic_btn
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_mic_locator(mock_page)
    assert loc == mock_datatid_btn
    assert "toggle-mute" in sel


@pytest.mark.asyncio
async def test_teams_data_tid_camera_selector_priority():
    """Verify that Teams-specific data-tid selector has priority for camera toggle."""
    mock_page = _create_mock_page()
    mock_datatid_btn = _create_mock_locator(is_visible=True, data_tid="toggle-video", aria_checked="true")
    mock_generic_btn = _create_mock_locator(is_visible=True, text="Camera", aria_checked="true")

    def router(sel):
        if "toggle-video" in sel or "prejoin-camera-toggle" in sel:
            return mock_datatid_btn
        if "Camera" in sel:
            return mock_generic_btn
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_cam_locator(mock_page)
    assert loc == mock_datatid_btn
    assert "toggle-video" in sel


@pytest.mark.asyncio
async def test_teams_audio_device_dropdown_combobox_rejected():
    """Verify that audio device dropdown / combobox is not selected as microphone toggle."""
    mock_page = _create_mock_page()
    mock_combobox = _create_mock_locator(is_visible=True, text="Microphone Array (Realtek)", aria_label="Audio Device")
    mock_combobox.evaluate = AsyncMock(side_effect=lambda script, *args: True if "role === 'combobox'" in script or "includes('device')" in script else {})
    
    mock_actual_toggle = _create_mock_locator(is_visible=True, data_tid="toggle-mute", aria_checked="false")

    def router(sel):
        if "toggle-mute" in sel:
            return mock_actual_toggle
        if "Microphone Array" in sel:
            return mock_combobox
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_mic_locator(mock_page)
    assert loc == mock_actual_toggle
    assert loc != mock_combobox


@pytest.mark.asyncio
async def test_teams_video_device_dropdown_combobox_rejected():
    """Verify that video device dropdown / settings button is not selected as camera toggle."""
    mock_page = _create_mock_page()
    mock_combobox = _create_mock_locator(is_visible=True, text="Integrated Camera", aria_label="Video Device")
    mock_combobox.evaluate = AsyncMock(side_effect=lambda script, *args: True if "role === 'combobox'" in script or "includes('device')" in script else {})
    
    mock_actual_toggle = _create_mock_locator(is_visible=True, data_tid="toggle-video", aria_checked="false")

    def router(sel):
        if "toggle-video" in sel:
            return mock_actual_toggle
        if "Camera" in sel:
            return mock_combobox
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_cam_locator(mock_page)
    assert loc == mock_actual_toggle
    assert loc != mock_combobox


@pytest.mark.asyncio
async def test_teams_irrelevant_button_near_microphone_not_selected():
    """Verify dropdown chevron button near Microphone is not selected when switch is present."""
    mock_page = _create_mock_page()
    mock_chevron_btn = _create_mock_locator(is_visible=True, text="", aria_label="More microphone options")
    mock_actual_switch = _create_mock_locator(is_visible=True, aria_checked="false", aria_label="Turn off microphone")

    def router(sel):
        if "[role='switch']" in sel or "toggle-mute" in sel:
            return mock_actual_switch
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_mic_locator(mock_page)
    assert loc == mock_actual_switch
    assert loc != mock_chevron_btn


@pytest.mark.asyncio
async def test_teams_irrelevant_button_near_camera_not_selected():
    """Verify settings button near Camera is not selected when switch is present."""
    mock_page = _create_mock_page()
    mock_settings_btn = _create_mock_locator(is_visible=True, text="", aria_label="Background settings")
    mock_actual_switch = _create_mock_locator(is_visible=True, aria_checked="false", aria_label="Turn off camera")

    def router(sel):
        if "[role='switch']" in sel or "toggle-video" in sel:
            return mock_actual_switch
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    loc, sel = await joiner._find_cam_locator(mock_page)
    assert loc == mock_actual_switch
    assert loc != mock_settings_btn


@pytest.mark.asyncio
async def test_teams_exact_2_second_wait_occurs_only_after_both_verified_off():
    """Verify exact 2.0s delay occurs only after both mic and camera are verified OFF."""
    mock_page = _create_mock_page()
    mock_mic = _create_mock_locator(is_visible=True, aria_checked="false")
    mock_cam = _create_mock_locator(is_visible=True, aria_checked="false")

    def router(sel):
        if "mic" in sel or "Microphone" in sel or "Audio" in sel:
            return mock_mic
        if "cam" in sel or "Camera" in sel or "Video" in sel:
            return mock_cam
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=router)
    joiner = TeamsJoiner()
    sleep_durations = []

    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock(side_effect=lambda s, **kw: sleep_durations.append(s))):
        result = await joiner._ensure_mic_cam_off(mock_page)
        assert result is True
        assert sleep_durations[-1] == 2.0


@pytest.mark.asyncio
async def test_teams_click_join_button():
    """Verify locating and clicking 'Join now' button."""
    mock_page = _create_mock_page()
    mock_join_btn = _create_mock_locator(is_visible=True, is_disabled=False)
    mock_page.locator = MagicMock(return_value=mock_join_btn)

    joiner = TeamsJoiner()
    clicked = await joiner._click_join_button(mock_page)
    assert clicked is True
    mock_join_btn.click.assert_awaited_once()


@pytest.mark.asyncio
async def test_teams_click_join_button_waits_for_enabled_state():
    """Verify join button polling until enabled when initially disabled."""
    mock_page = _create_mock_page()
    mock_join_btn = _create_mock_locator(is_visible=True)

    disabled_states = [True, False]
    mock_join_btn.is_disabled = AsyncMock(side_effect=lambda: disabled_states.pop(0) if disabled_states else False)
    mock_page.locator = MagicMock(return_value=mock_join_btn)

    joiner = TeamsJoiner()
    with patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        clicked = await joiner._click_join_button(mock_page)
        assert clicked is True
        mock_join_btn.click.assert_awaited_once()



@pytest.mark.asyncio
async def test_teams_waiting_lobby_then_admission_success():
    """Verify remaining in lobby until admitted into meeting."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()

    is_meeting_sequence = [False, True]
    is_lobby_sequence = [True, False]

    async def mock_is_in_meeting(page):
        return is_meeting_sequence.pop(0) if is_meeting_sequence else True

    async def mock_is_in_lobby(page):
        return is_lobby_sequence.pop(0) if is_lobby_sequence else False

    with patch.object(joiner, "_is_in_meeting", side_effect=mock_is_in_meeting), \
         patch.object(joiner, "_is_in_lobby", side_effect=mock_is_in_lobby), \
         patch.object(joiner, "_is_denied_or_ended", return_value=False), \
         patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        
        success = await joiner._wait_for_admission_or_meeting(mock_page, timeout_sec=10)
        assert success is True


@pytest.mark.asyncio
async def test_teams_admission_denied():
    """Verify denial/ended detection raises TeamsAccessDeniedException."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()

    with patch.object(joiner, "_is_in_meeting", return_value=False), \
         patch.object(joiner, "_is_in_lobby", return_value=False), \
         patch.object(joiner, "_is_denied_or_ended", return_value=True):
        
        with pytest.raises(TeamsAccessDeniedException):
            await joiner._wait_for_admission_or_meeting(mock_page, timeout_sec=10)


@pytest.mark.asyncio
async def test_teams_admission_timeout():
    """Verify admission wait raises TeamsJoinException on timeout."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()

    with patch.object(joiner, "_is_in_meeting", return_value=False), \
         patch.object(joiner, "_is_in_lobby", return_value=True), \
         patch.object(joiner, "_is_denied_or_ended", return_value=False), \
         patch.object(joiner, "_interruptible_sleep", new=AsyncMock()):
        
        with pytest.raises(TeamsJoinException) as exc:
            await joiner._wait_for_admission_or_meeting(mock_page, timeout_sec=0.01)
        assert "Timed out" in str(exc.value)


@pytest.mark.asyncio
async def test_teams_stop_during_navigation():
    """Verify stop_check stops join before/during navigation."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()

    with pytest.raises(TeamsStoppedException):
        await joiner.join(
            page=mock_page,
            meet_url="https://teams.microsoft.com/l/meetup-join/123",
            stop_check=lambda: True,
        )


@pytest.mark.asyncio
async def test_teams_stop_during_prejoin():
    """Verify stop event aborts during pre-join configuration."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()
    stop_evt = asyncio.Event()
    stop_evt.set()

    with pytest.raises(TeamsStoppedException):
        await joiner._ensure_mic_cam_off(mock_page, stop_event=stop_evt)


@pytest.mark.asyncio
async def test_teams_stop_during_2s_prejoin_delay():
    """Verify stop event triggers during the 2.0s stability wait."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()
    mock_btn = _create_mock_locator(is_visible=True, text="Mute", aria_checked="false")
    mock_page.locator = MagicMock(return_value=mock_btn)

    stop_evt = asyncio.Event()

    async def trigger_stop(seconds, **kw):
        if seconds == 2.0:
            stop_evt.set()
            joiner._check_stop(stop_event=stop_evt)

    with patch.object(joiner, "_interruptible_sleep", side_effect=trigger_stop):
        with pytest.raises(TeamsStoppedException):
            await joiner._ensure_mic_cam_off(mock_page, stop_event=stop_evt)


@pytest.mark.asyncio
async def test_teams_stop_during_join_button_click():
    """Verify stop event aborts right before join button click."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()
    stop_evt = asyncio.Event()
    stop_evt.set()

    with pytest.raises(TeamsStoppedException):
        await joiner._click_join_button(mock_page, stop_event=stop_evt)


@pytest.mark.asyncio
async def test_teams_stop_during_lobby_wait():
    """Verify stop event aborts during waiting room polling."""
    mock_page = _create_mock_page()
    joiner = TeamsJoiner()
    stop_evt = asyncio.Event()

    async def trigger_stop(*args, **kwargs):
        stop_evt.set()
        joiner._check_stop(stop_event=stop_evt)

    with patch.object(joiner, "_is_in_meeting", return_value=False), \
         patch.object(joiner, "_is_in_lobby", return_value=True), \
         patch.object(joiner, "_is_denied_or_ended", return_value=False), \
         patch.object(joiner, "_interruptible_sleep", side_effect=trigger_stop):
        
        with pytest.raises(TeamsStoppedException):
            await joiner._wait_for_admission_or_meeting(mock_page, timeout_sec=30, stop_event=stop_evt)


@pytest.mark.asyncio
async def test_teams_full_orchestration_success():
    """Verify full successful join workflow orchestration."""
    mock_page = _create_mock_page()
    adapter = TeamsAdapter()

    with patch.object(TeamsJoiner, "_handle_web_launcher", new=AsyncMock()), \
         patch.object(TeamsJoiner, "_wait_for_prejoin_page", new=AsyncMock()), \
         patch.object(TeamsJoiner, "_handle_display_name", new=AsyncMock()), \
         patch.object(TeamsJoiner, "_ensure_mic_cam_off", new=AsyncMock(return_value=True)), \
         patch.object(TeamsJoiner, "_click_join_button", new=AsyncMock(return_value=True)), \
         patch.object(TeamsJoiner, "_wait_for_admission_or_meeting", new=AsyncMock(return_value=True)), \
         patch.object(TeamsJoiner, "_interruptible_sleep", new=AsyncMock()):
        
        res = await adapter.join(
            page=mock_page,
            meet_url="https://teams.microsoft.com/l/meetup-join/123",
            display_name="Teams Bot",
        )
        assert res is True
        mock_page.goto.assert_awaited_once()


# ============================================================================
# Phase 2: Monitor & Leave Meeting Tests
# ============================================================================

@pytest.mark.asyncio
async def test_teams_monitor_in_meeting_check():
    """Verify TeamsMonitor is_still_in_meeting checks in-meeting indicators."""
    mock_page = _create_mock_page()
    def locator_router(selector):
        if selector in TEAMS_SELECTORS["in_meeting_indicators"]:
            return _create_mock_locator(is_visible=True)
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=locator_router)

    monitor = TeamsMonitor(page=mock_page)
    assert await monitor.is_still_in_meeting() is True


@pytest.mark.asyncio
async def test_teams_leave_meeting_keyboard_activation_success():
    """Verify keyboard-first Leave button activation and departure confirmation."""
    mock_page = _create_mock_page()
    mock_leave_btn = _create_mock_locator(is_visible=True)
    mock_page.locator = MagicMock(return_value=mock_leave_btn)

    monitor = TeamsMonitor(page=mock_page)

    with patch.object(monitor, "_reveal_meeting_controls", new=AsyncMock()), \
         patch.object(monitor, "_find_leave_button", new=AsyncMock(return_value=mock_leave_btn)), \
         patch.object(monitor, "_find_confirmation_button", new=AsyncMock(return_value=None)), \
         patch.object(monitor, "wait_until_left_meeting", new=AsyncMock(return_value=True)):
        
        result = await monitor.leave_meeting()
        assert result is True
        mock_leave_btn.focus.assert_awaited_once()
        mock_page.keyboard.press.assert_awaited_once_with("Enter")


@pytest.mark.asyncio
async def test_teams_leave_meeting_with_confirmation_dialog():
    """Verify detecting and confirming Leave Meeting popup dialog."""
    mock_page = _create_mock_page()
    mock_leave_btn = _create_mock_locator(is_visible=True)
    mock_confirm_btn = _create_mock_locator(is_visible=True)

    monitor = TeamsMonitor(page=mock_page)

    with patch.object(monitor, "_reveal_meeting_controls", new=AsyncMock()), \
         patch.object(monitor, "_find_leave_button", new=AsyncMock(return_value=mock_leave_btn)), \
         patch.object(monitor, "_find_confirmation_button", new=AsyncMock(return_value=mock_confirm_btn)), \
         patch.object(monitor, "wait_until_left_meeting", new=AsyncMock(return_value=True)):
        
        result = await monitor.leave_meeting()
        assert result is True
        mock_leave_btn.focus.assert_awaited_once()
        mock_confirm_btn.focus.assert_awaited_once()
        assert mock_page.keyboard.press.await_count == 2


@pytest.mark.asyncio
async def test_teams_leave_meeting_keyboard_fails_pointer_fallback_success():
    """Verify fallback to 1 pointer click if keyboard activation does not produce confirmation."""
    mock_page = _create_mock_page()
    mock_leave_btn = _create_mock_locator(is_visible=True)

    monitor = TeamsMonitor(page=mock_page)

    # wait_until_left_meeting returns False on first early check (2.0s), then True after pointer click
    depart_sequence = [False, True]
    async def mock_departure(*args, **kw):
        return depart_sequence.pop(0) if depart_sequence else True

    with patch.object(monitor, "_reveal_meeting_controls", new=AsyncMock()), \
         patch.object(monitor, "_find_leave_button", new=AsyncMock(return_value=mock_leave_btn)), \
         patch.object(monitor, "_find_confirmation_button", new=AsyncMock(return_value=None)), \
         patch.object(monitor, "wait_until_left_meeting", side_effect=mock_departure):
        
        result = await monitor.leave_meeting()
        assert result is True
        mock_leave_btn.click.assert_awaited_once()


@pytest.mark.asyncio
async def test_teams_leave_both_activations_fail_returns_false():
    """Verify safe failure (returns False) when neither keyboard nor pointer confirms departure."""
    mock_page = _create_mock_page()
    mock_leave_btn = _create_mock_locator(is_visible=True)

    monitor = TeamsMonitor(page=mock_page)

    with patch.object(monitor, "_reveal_meeting_controls", new=AsyncMock()), \
         patch.object(monitor, "_find_leave_button", new=AsyncMock(return_value=mock_leave_btn)), \
         patch.object(monitor, "_find_confirmation_button", new=AsyncMock(return_value=None)), \
         patch.object(monitor, "wait_until_left_meeting", new=AsyncMock(return_value=False)):
        
        result = await monitor.leave_meeting()
        assert result is False


@pytest.mark.asyncio
async def test_teams_leave_meeting_already_ended():
    """Verify leave succeeds if meeting was already ended when Leave button was sought."""
    mock_page = _create_mock_page()
    mock_ended_loc = _create_mock_locator(is_visible=True)

    monitor = TeamsMonitor(page=mock_page)

    with patch.object(monitor, "_reveal_meeting_controls", new=AsyncMock()), \
         patch.object(monitor, "_find_leave_button", new=AsyncMock(return_value=None)), \
         patch.object(mock_page, "locator", return_value=mock_ended_loc):
        
        result = await monitor.leave_meeting()
        assert result is True


@pytest.mark.asyncio
async def test_teams_actual_departure_verification_call_ended():
    """Verify wait_until_left_meeting confirms departure when call ended indicator is present."""
    mock_page = _create_mock_page()
    mock_loc = _create_mock_locator(is_visible=True)
    mock_page.locator = MagicMock(return_value=mock_loc)

    monitor = TeamsMonitor(page=mock_page)
    assert await monitor.wait_until_left_meeting(timeout_seconds=2.0) is True


@pytest.mark.asyncio
async def test_teams_actual_departure_timeout_fails():
    """Verify wait_until_left_meeting returns False when in-meeting controls remain indefinitely."""
    mock_page = _create_mock_page()
    # In-meeting controls are visible, call ended indicators are NOT visible
    def locator_router(selector):
        if selector in TEAMS_SELECTORS["in_meeting_indicators"]:
            return _create_mock_locator(is_visible=True)
        return _create_mock_locator(is_visible=False)

    mock_page.locator = MagicMock(side_effect=locator_router)

    monitor = TeamsMonitor(page=mock_page)
    assert await monitor.wait_until_left_meeting(timeout_seconds=0.2) is False


# ============================================================================
# Coordinator & Stop Lifecycle Integration Tests for Teams
# ============================================================================

@pytest.mark.asyncio
async def test_coordinator_teams_stop_idempotent():
    """Verify calling stop_meeting multiple times on Teams session is safe and idempotent."""
    from app.meet.coordinator import MeetingCoordinator

    coord = MeetingCoordinator()
    meeting = db.create_meeting(meet_url="https://teams.microsoft.com/l/meetup-join/123", platform=MeetingPlatform.TEAMS)

    mock_monitor = MagicMock()
    mock_monitor.request_stop = MagicMock()
    coord._active_sessions[meeting.id] = {
        "task": None,
        "thread": None,
        "browser": None,
        "monitor": mock_monitor,
        "is_stopped": False,
    }

    await coord.stop_meeting(meeting.id)
    assert coord._active_sessions[meeting.id]["is_stopped"] is True
    mock_monitor.request_stop.assert_called_once()

    # Second call must be idempotent
    await coord.stop_meeting(meeting.id)
    assert mock_monitor.request_stop.call_count == 1


@pytest.mark.asyncio
async def test_coordinator_blocks_post_processing_when_teams_leave_fails():
    """Verify that when Teams leave is unconfirmed (monitor_until_end returns False), post-processing is blocked."""
    from app.meet.coordinator import MeetingCoordinator
    from app.meet.browser import MeetBrowser

    coord = MeetingCoordinator()
    meeting = db.create_meeting(meet_url="https://teams.microsoft.com/l/meetup-join/123", platform=MeetingPlatform.TEAMS)

    mock_adapter = MagicMock()
    mock_adapter.join = AsyncMock(return_value=True)
    mock_adapter.is_in_meeting = AsyncMock(return_value=True)
    
    mock_monitor = MagicMock()
    mock_monitor._stop_event = asyncio.Event()
    # Simulate leave failure returning False
    mock_monitor.monitor_until_end = AsyncMock(return_value=False)
    mock_adapter.get_monitor = MagicMock(return_value=mock_monitor)

    mock_page = _create_mock_page()
    mock_browser = MagicMock()
    mock_browser.launch = AsyncMock()
    mock_browser.get_or_create_page = AsyncMock(return_value=mock_page)

    from app.transcription.whisper_service import whisper_service
    from app.summarization.ollama_service import ollama_service

    mock_whisper = MagicMock()
    mock_ollama_notes = MagicMock()
    mock_ollama_summary = MagicMock()

    with patch.object(whisper_service, "transcribe", mock_whisper), \
         patch.object(ollama_service, "generate_notes", mock_ollama_notes), \
         patch.object(ollama_service, "generate_summary", mock_ollama_summary), \
         patch.object(sys.modules["app.meet.coordinator"], "get_platform_adapter", return_value=mock_adapter), \
         patch.object(sys.modules["app.meet.coordinator"], "MeetBrowser", return_value=mock_browser), \
         patch.object(sys.modules["app.meet.coordinator"], "AudioCapture") as mock_audio:

        mock_audio_inst = MagicMock()
        mock_audio_inst.is_recording = True
        mock_audio_inst.stop = MagicMock(return_value=None)
        mock_audio.return_value = mock_audio_inst

        await coord._run_pipeline(meeting.id, meeting.meet_url)

        # Gating check: Whisper and Ollama must NOT have been called
        mock_whisper.assert_not_called()
        mock_ollama_notes.assert_not_called()
        mock_ollama_summary.assert_not_called()

        updated_meeting = db.get_meeting(meeting.id)
        assert updated_meeting.status == BotState.STOPPED
        assert "departure could not be confirmed" in (updated_meeting.error_message or "")
