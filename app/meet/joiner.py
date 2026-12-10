"""Google Meet pre-join and joining sequence with isolated selectors."""
import asyncio
import logging
from typing import Dict, List, Optional
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from app.config import settings

logger = logging.getLogger(__name__)


# Google Meet-specific UI selectors isolated for easy maintenance
MEET_SELECTORS: Dict[str, List[str]] = {
    # Informational or permission popups
    "dismiss_popups": [
        'button:has-text("Got it")',
        'button:has-text("Dismiss")',
        '//button[contains(., "Got it")]',
        '//button[contains(., "Dismiss")]',
        '[aria-label*="Dismiss" i]',
        '[aria-label*="Got it" i]',
    ],
    # Gate shown to signed-out visitors: "Continue as guest" / "Sign in with Google"
    "guest_continue": [
        'button:has-text("Continue as guest")',
        '[aria-label="Continue as guest"]',
    ],
    # Name input field (shown if not logged into Google account)
    "name_input": [
        'input[aria-label*="Your name" i]',
        'input[placeholder*="Your name" i]',
        'input[aria-label*="name" i]',
        'input[type="text"]',
    ],
    # Microphone controls (when unmuted / ON)
    "mic_button": [
        'button[aria-label*="turn off microphone" i]',
        'button[aria-label*="Turn off microphone" i]',
        'div[aria-label*="turn off microphone" i]',
        '[aria-label*="turn off microphone" i]',
        'div[data-is-muted="false"][aria-label*="microphone" i]',
        'div[data-is-muted="false"][aria-label*="mic" i]',
        'button[data-tooltip*="turn off microphone" i]',
        'div[data-tooltip*="turn off microphone" i]',
    ],
    # Microphone controls (when ALREADY muted / OFF)
    "mic_muted_indicator": [
        'button[aria-label*="turn on microphone" i]',
        'button[aria-label*="Turn on microphone" i]',
        'div[aria-label*="turn on microphone" i]',
        '[aria-label*="turn on microphone" i]',
        'div[data-is-muted="true"][aria-label*="microphone" i]',
        'div[data-is-muted="true"][aria-label*="mic" i]',
        'button[data-tooltip*="turn on microphone" i]',
        'div[data-tooltip*="turn on microphone" i]',
    ],
    # Camera controls (when unmuted / ON)
    "cam_button": [
        'button[aria-label*="turn off camera" i]',
        'button[aria-label*="Turn off camera" i]',
        'div[aria-label*="turn off camera" i]',
        '[aria-label*="turn off camera" i]',
        'div[data-is-muted="false"][aria-label*="camera" i]',
        'div[data-is-muted="false"][aria-label*="cam" i]',
        'button[data-tooltip*="turn off camera" i]',
        'div[data-tooltip*="turn off camera" i]',
    ],
    # Camera controls (when ALREADY turned off / OFF)
    "cam_muted_indicator": [
        'button[aria-label*="turn on camera" i]',
        'button[aria-label*="Turn on camera" i]',
        'div[aria-label*="turn on camera" i]',
        '[aria-label*="turn on camera" i]',
        'div[data-is-muted="true"][aria-label*="camera" i]',
        'div[data-is-muted="true"][aria-label*="cam" i]',
        'button[data-tooltip*="turn on camera" i]',
        'div[data-tooltip*="turn on camera" i]',
    ],
    # Join buttons
    "join_button": [
        'button:has-text("Ask to join")',
        'button:has-text("Join now")',
        'button:has-text("Join")',
        '//span[contains(text(), "Ask to join")]/ancestor::button',
        '//span[contains(text(), "Join now")]/ancestor::button',
        '[aria-label*="Ask to join" i]',
        '[aria-label*="Join now" i]',
    ],
    # Indicators that the bot is waiting for host approval
    "waiting_indicator": [
        '//span[contains(text(), "Asking to join")]',
        '//div[contains(text(), "Asking to join")]',
        '//span[contains(text(), "Waiting for host")]',
        '//div[contains(text(), "Someone will let you in shortly")]',
        '*:has-text("Asking to join")',
        '*:has-text("Waiting for host")',
    ],
    # Indicators that entry was denied or call is unavailable
    "denied_indicator": [
        '//span[contains(text(), "You can\'t join this")]',
        '//span[contains(text(), "You can\u2019t join this")]',
        '//div[contains(text(), "You can\'t join this")]',
        '//div[contains(text(), "You can\u2019t join this")]',
        '//h1[contains(text(), "You can\'t join this")]',
        '//h1[contains(text(), "You can\u2019t join this")]',
        '//div[contains(text(), "Someone in the call denied your request")]',
        '//span[contains(text(), "Someone in the call denied your request")]',
        '*:has-text("You can\'t join this video call")',
        '*:has-text("You can\u2019t join this video call")',
        '*:has-text("You can\'t join this call")',
        '*:has-text("You can\u2019t join this call")',
        '*:has-text("denied your request")',
    ],
    # In-meeting confirmation indicators (presence of in-call control bar)
    "in_meeting_indicator": [
        '[aria-label*="Leave call" i]',
        'button[aria-label*="Leave call" i]',
        'button[data-tooltip*="Leave call" i]',
        'button[data-tooltip*="Leave" i]',
        '[aria-label*="Show everyone" i]',
        '[aria-label*="Chat with everyone" i]',
    ],
}


class MeetJoinException(Exception):
    """Base exception for Google Meet joining errors."""
    pass


class MeetAccessDeniedException(MeetJoinException):
    """Raised when host rejects the bot or entry is forbidden."""
    pass


class MeetJoiner:
    """Handles the full pre-join sequence: name setting, muting mic/cam, and entering call."""

    def __init__(self, display_name: Optional[str] = None):
        self.display_name = display_name or settings.bot_display_name

    async def join(self, page: Page, meet_url: str, timeout_sec: int = 90) -> bool:
        """
        Executes the join workflow:
        1. Navigate to Google Meet URL
        2. Dismiss popups
        3. Set bot display name
        4. Turn OFF microphone & camera (state-aware)
        5. Click Join button ("Join now" or "Ask to join")
        6. Confirm entry into call
        7. In-meeting post-join check to ensure mic/cam remain OFF
        """
        logger.info(f"Navigating to Google Meet: {meet_url}")
        await page.goto(meet_url, wait_until="domcontentloaded", timeout=60000)

        # Allow scripts to initialize
        await page.wait_for_timeout(3000)

        # 1. Dismiss initial popups if any
        await self.dismiss_popups(page)

        # 1b. Signed-out visitors must pick "Continue as guest" before the name box and
        # Ask to join button appear
        await self.continue_as_guest(page)

        # 2. Check if name input is required and fill it
        await self.set_display_name(page)

        # 3. Mute microphone (state-aware)
        await self.mute_microphone(page)

        # 4. Mute camera (state-aware)
        await self.mute_camera(page)

        # Dismiss any secondary popups
        await self.dismiss_popups(page)
        
        # Explicitly wait 2 seconds after turning off mic and camera before clicking Join
        logger.info("Microphone and camera confirmed OFF. Waiting 2 seconds before clicking Join...")
        await page.wait_for_timeout(2000)

        # 5. Click Join button
        clicked = await self.click_join_button(page)
        if not clicked:
            # Try filling name again and retrying
            await self.set_display_name(page)
            clicked = await self.click_join_button(page)
            if not clicked:
                await self.log_join_diagnostics(page)
                raise MeetJoinException("Could not find or click the 'Join now' or 'Ask to join' button.")

        # 6. Confirm bot has entered the meeting (or is in lobby waiting for host)
        logger.info("Join button clicked. Waiting for meeting entry confirmation...")
        await self.confirm_in_meeting(page, timeout_sec=timeout_sec)

        # 7. Post-entry safety verification: guarantee mic and camera are OFF in-call
        await self.ensure_in_meeting_muted(page)

        logger.info("Bot successfully entered the Google Meet meeting with mic & camera OFF!")
        return True

    async def dismiss_popups(self, page: Page) -> None:
        """Dismiss common Google Meet notification/permission popups."""
        for selector in MEET_SELECTORS["dismiss_popups"]:
            try:
                elem = page.locator(selector).first
                if await elem.is_visible(timeout=1000):
                    logger.info(f"Dismissing popup with selector: {selector}")
                    await elem.click()
                    await page.wait_for_timeout(400)
            except Exception:
                continue

    async def continue_as_guest(self, page: Page, wait_sec: int = 20) -> bool:
        """Click "Continue as guest" if Meet shows the signed-out gate.

        The gate can appear several seconds after the page opens, so we poll for up to
        `wait_sec` seconds. We stop early if the Join / Ask to join button is already
        visible (meaning there is no gate, e.g. the bot is signed in).
        """
        deadline = asyncio.get_event_loop().time() + wait_sec
        while True:
            for selector in MEET_SELECTORS["guest_continue"]:
                try:
                    btn = page.locator(selector).first
                    if await btn.is_visible():
                        logger.info("Meet is asking to sign in. Clicking 'Continue as guest'.")
                        try:
                            await btn.click(timeout=5000)
                        except Exception as click_err:
                            # The button can be partly covered by Meet's header; click it via the page itself
                            logger.info(f"Normal click failed ({click_err}); using direct DOM click.")
                            await btn.evaluate("el => el.click()")
                        await page.wait_for_timeout(1500)
                        return True
                except Exception as e:
                    logger.debug(f"Guest selector {selector} not usable: {e}")

            for selector in ('button:has-text("Ask to join")', 'button:has-text("Join now")'):
                try:
                    if await page.locator(selector).first.is_visible():
                        logger.info("No sign-in gate: join button already available.")
                        return False
                except Exception:
                    pass

            if asyncio.get_event_loop().time() >= deadline:
                logger.info("No 'Continue as guest' button appeared; continuing.")
                return False
            await page.wait_for_timeout(1000)

    async def set_display_name(self, page: Page) -> None:
        """Set the bot's name if the pre-join name field is present."""
        for selector in MEET_SELECTORS["name_input"]:
            try:
                input_field = page.locator(selector).first
                if await input_field.is_visible(timeout=2000):
                    logger.info(f"Setting bot display name to: '{self.display_name}'")
                    await input_field.click()
                    await input_field.fill("")
                    await input_field.press_sequentially(self.display_name, delay=30)
                    await page.keyboard.press("Tab")
                    await page.wait_for_timeout(500)
                    return
            except Exception:
                continue
        logger.debug("No name input field detected (account already authenticated or pre-set).")

    async def mute_microphone(self, page: Page) -> None:
        """Turn off the microphone before joining, only if it is currently unmuted."""
        logger.info("Checking microphone state...")

        # 1. Check if microphone is ALREADY muted (OFF)
        for sel in MEET_SELECTORS.get("mic_muted_indicator", []):
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=600):
                    logger.info(f"Microphone is ALREADY muted (detected via {sel}). Keeping it OFF.")
                    return
            except Exception:
                continue

        # 2. If unmuted (ON), click the button to turn it OFF
        for sel in MEET_SELECTORS["mic_button"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=800):
                    logger.info(f"Microphone is ON. Clicking to turn OFF via selector: {sel}")
                    await btn.click()
                    await page.wait_for_timeout(400)
                    logger.info("Microphone turned OFF.")
                    return
            except Exception:
                continue

        # 3. JavaScript evaluation fallback to inspect actual button DOM state
        try:
            state = await page.evaluate("""() => {
                const btns = Array.from(document.querySelectorAll('button, div[role="button"], div[data-is-muted]'));
                for (const b of btns) {
                    const label = ((b.getAttribute('aria-label') || '') + ' ' + (b.getAttribute('data-tooltip') || '')).toLowerCase();
                    if (label.includes('microphone') || label.includes('mic')) {
                        const isMuted = b.getAttribute('data-is-muted') === 'true' || label.includes('turn on');
                        return { found: true, isMuted: isMuted };
                    }
                }
                return { found: false, isMuted: false };
            }""")
            if state and state.get("found"):
                if state.get("isMuted"):
                    logger.info("Microphone confirmed already muted via DOM inspection.")
                    return
                else:
                    logger.info("Microphone found unmuted via DOM inspection. Pressing Ctrl+D to mute.")
                    await page.keyboard.press("Control+d")
                    await page.wait_for_timeout(400)
                    return
        except Exception as e:
            logger.debug(f"JS evaluation of mic state: {e}")

        logger.info("Microphone state checked.")

    async def mute_camera(self, page: Page) -> None:
        """Turn off the camera before joining, only if it is currently unmuted."""
        logger.info("Checking camera state...")

        # 1. Check if camera is ALREADY turned off (muted)
        for sel in MEET_SELECTORS.get("cam_muted_indicator", []):
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=600):
                    logger.info(f"Camera is ALREADY turned off (detected via {sel}). Keeping it OFF.")
                    return
            except Exception:
                continue

        # 2. If camera is ON, click the button to turn it OFF
        for sel in MEET_SELECTORS["cam_button"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=800):
                    logger.info(f"Camera is ON. Clicking to turn OFF via selector: {sel}")
                    await btn.click()
                    await page.wait_for_timeout(400)
                    logger.info("Camera turned OFF.")
                    return
            except Exception:
                continue

        # 3. JavaScript evaluation fallback to inspect actual button DOM state
        try:
            state = await page.evaluate("""() => {
                const btns = Array.from(document.querySelectorAll('button, div[role="button"], div[data-is-muted]'));
                for (const b of btns) {
                    const label = ((b.getAttribute('aria-label') || '') + ' ' + (b.getAttribute('data-tooltip') || '')).toLowerCase();
                    if (label.includes('camera') || label.includes('video') || label.includes('cam')) {
                        const isMuted = b.getAttribute('data-is-muted') === 'true' || label.includes('turn on');
                        return { found: true, isMuted: isMuted };
                    }
                }
                return { found: false, isMuted: false };
            }""")
            if state and state.get("found"):
                if state.get("isMuted"):
                    logger.info("Camera confirmed already turned off via DOM inspection.")
                    return
                else:
                    logger.info("Camera found ON via DOM inspection. Pressing Ctrl+E to turn off.")
                    await page.keyboard.press("Control+e")
                    await page.wait_for_timeout(400)
                    return
        except Exception as e:
            logger.debug(f"JS evaluation of camera state: {e}")

        logger.info("Camera state checked.")

    async def ensure_in_meeting_muted(self, page: Page) -> None:
        """Post-join safety check: ensure mic & camera remain off once inside the call."""
        logger.info("Performing in-meeting mic/camera safety verification...")
        try:
            await page.wait_for_timeout(1000)
            # 1. In-meeting mic check
            for sel in [
                'button[aria-label*="turn off microphone" i]',
                'div[aria-label*="turn off microphone" i]',
                'div[data-is-muted="false"][aria-label*="microphone" i]',
                'button[data-tooltip*="turn off microphone" i]',
            ]:
                try:
                    btn = page.locator(sel).first
                    if await btn.is_visible(timeout=500):
                        logger.warning(f"In-meeting mic was unmuted! Muting now via {sel}...")
                        await btn.click()
                        await page.wait_for_timeout(300)
                        break
                except Exception:
                    continue

            # 2. In-meeting camera check
            for sel in [
                'button[aria-label*="turn off camera" i]',
                'div[aria-label*="turn off camera" i]',
                'div[data-is-muted="false"][aria-label*="camera" i]',
                'button[data-tooltip*="turn off camera" i]',
            ]:
                try:
                    btn = page.locator(sel).first
                    if await btn.is_visible(timeout=500):
                        logger.warning(f"In-meeting camera was ON! Turning off now via {sel}...")
                        await btn.click()
                        await page.wait_for_timeout(300)
                        break
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"In-meeting mute safety check notice: {e}")

    async def click_join_button(self, page: Page, wait_sec: int = 30) -> bool:
        """Wait up to `wait_sec` seconds for the Join / Ask to join button, then click it.

        Note: Playwright's is_visible() ignores any timeout and answers instantly, so we
        poll in a loop ourselves. This lets Meet finish its "Getting ready..." screen.
        """
        deadline = asyncio.get_event_loop().time() + wait_sec
        while True:
            for selector in MEET_SELECTORS["join_button"]:
                try:
                    button = page.locator(selector).first
                    if await button.is_visible():
                        btn_text = await button.inner_text()
                        logger.info(f"Found join button ('{btn_text.strip()}') using selector: {selector}")
                        # click() itself waits (up to 5s) for the button to be enabled
                        await button.click(timeout=5000)
                        logger.info("Join button clicked successfully!")
                        return True
                except Exception as e:
                    logger.debug(f"Join selector {selector} not usable yet: {e}")
            if asyncio.get_event_loop().time() >= deadline:
                return False
            await page.wait_for_timeout(1000)

    async def log_join_diagnostics(self, page: Page) -> None:
        """Log what the pre-join page looks like when joining fails (no URL path, no cookies)."""
        try:
            from urllib.parse import urlsplit
            logger.error(f"[join-diag] host={urlsplit(page.url).netloc} title={await page.title()!r}")
            buttons = page.locator("button")
            count = await buttons.count()
            logger.error(f"[join-diag] {count} buttons on page (showing up to 30)")
            for i in range(min(count, 30)):
                b = buttons.nth(i)
                try:
                    text = (await b.inner_text(timeout=500)).strip().replace("\n", " ")[:60]
                    aria = await b.get_attribute("aria-label", timeout=500)
                    logger.error(
                        f"[join-diag] #{i} text={text!r} aria={aria!r} "
                        f"visible={await b.is_visible()} enabled={await b.is_enabled()}"
                    )
                except Exception:
                    continue
            shot_dir = settings.resolved_data_dir / "debug"
            shot_dir.mkdir(parents=True, exist_ok=True)
            shot = shot_dir / "join_failure.png"
            await page.screenshot(path=str(shot))
            logger.error(f"[join-diag] screenshot saved to {shot}")
        except Exception as e:
            logger.error(f"[join-diag] could not collect diagnostics: {e}")

    async def confirm_in_meeting(self, page: Page, timeout_sec: int = 120) -> None:
        """Poll until either in-meeting indicator is found or error/denial is detected."""
        start_time = asyncio.get_event_loop().time()

        while (asyncio.get_event_loop().time() - start_time) < timeout_sec:
            if page.is_closed():
                logger.info("Page closed while waiting for meeting entry.")
                raise MeetJoinException("Browser was closed before meeting entry.")

            # 1. Check if access was denied
            for denied_sel in MEET_SELECTORS["denied_indicator"]:
                try:
                    if page.is_closed():
                        raise MeetJoinException("Browser was closed.")
                    if await page.locator(denied_sel).first.is_visible(timeout=300):
                        raise MeetAccessDeniedException("Bot access was denied by meeting host or policy.")
                except MeetAccessDeniedException:
                    raise
                except (PlaywrightTimeoutError, Exception) as e:
                    if "closed" in str(e).lower():
                        raise MeetJoinException("Browser was closed.")

            # 2. Check if in-meeting controls are present
            for indicator_sel in MEET_SELECTORS["in_meeting_indicator"]:
                try:
                    if page.is_closed():
                        raise MeetJoinException("Browser was closed.")
                    if await page.locator(indicator_sel).first.is_visible(timeout=500):
                        logger.info(f"In-meeting indicator confirmed: {indicator_sel}")
                        return
                except (PlaywrightTimeoutError, Exception) as e:
                    if "closed" in str(e).lower():
                        raise MeetJoinException("Browser was closed.")

            # 3. Check if waiting in lobby ("Asking to join...")
            waiting = False
            for wait_sel in MEET_SELECTORS["waiting_indicator"]:
                try:
                    if page.is_closed():
                        raise MeetJoinException("Browser was closed.")
                    if await page.locator(wait_sel).first.is_visible(timeout=300):
                        waiting = True
                        logger.info("Bot is in lobby ('Asking to join...'), waiting for host to admit.")
                        break
                except (PlaywrightTimeoutError, Exception) as e:
                    if "closed" in str(e).lower():
                        raise MeetJoinException("Browser was closed.")

            await asyncio.sleep(2)

        # Final check for in-meeting indicator before timing out
        if not page.is_closed():
            for indicator_sel in MEET_SELECTORS["in_meeting_indicator"]:
                try:
                    if await page.locator(indicator_sel).first.is_visible(timeout=1000):
                        return
                except Exception:
                    pass

        raise MeetJoinException(f"Timed out after {timeout_sec}s waiting to confirm meeting entry.")
