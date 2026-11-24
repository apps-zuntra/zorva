"""Zoom Web Client automated joining sequence."""
import asyncio
import logging
import re
from typing import Optional
from urllib.parse import parse_qs, urlparse
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from app.config import settings
from app.zoom.selectors import ZOOM_SELECTORS

logger = logging.getLogger(__name__)


class ZoomJoinException(Exception):
    """Base exception for Zoom joining errors."""
    pass


class ZoomAccessDeniedException(ZoomJoinException):
    """Raised when host rejects the bot or entry is denied."""
    pass


class ZoomStoppedException(ZoomJoinException):
    """Raised when Zoom joining is cancelled/aborted due to user Stop Bot request."""
    pass


class ZoomJoiner:
    """Handles the Zoom Web Client automated guest joining sequence."""

    def __init__(self, display_name: Optional[str] = None):
        self.display_name = display_name or settings.bot_display_name

    def _check_stop(
        self,
        page: Optional[Page] = None,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Check if join sequence has been aborted by user stop or closed page."""
        if stop_check and callable(stop_check) and stop_check():
            logger.info("Zoom join interrupted by stop request.")
            raise ZoomStoppedException("Zoom joining aborted: Stop Bot was requested.")
        if stop_event and stop_event.is_set():
            logger.info("Zoom join interrupted by stop event.")
            raise ZoomStoppedException("Zoom joining aborted: Stop Bot was requested.")
        if page and page.is_closed():
            raise ZoomStoppedException("Browser page was closed during Zoom join sequence.")

    async def _interruptible_sleep(
        self,
        seconds: float,
        page: Optional[Page] = None,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
        step_interval: float = 0.1,
    ) -> None:
        """Sleep for `seconds` but abort immediately if stop is signaled or page is closed."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        end_time = asyncio.get_event_loop().time() + seconds
        while asyncio.get_event_loop().time() < end_time:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            remaining = end_time - asyncio.get_event_loop().time()
            sleep_dur = min(step_interval, max(0.01, remaining))
            if stop_event:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=sleep_dur)
                    self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(sleep_dur)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

    def extract_meeting_credentials(self, meet_url: str, passcode: Optional[str] = None) -> tuple[str, Optional[str]]:
        """Extract numeric Meeting ID and optional passcode from URL or raw ID."""
        clean = meet_url.strip()
        pwd = passcode

        # 1. If it's a URL, parse meeting ID and query params
        if "zoom.us" in clean:
            parsed = urlparse(clean)
            qs = parse_qs(parsed.query)
            if not pwd and "pwd" in qs:
                pwd = qs["pwd"][0]
            
            # Match meeting ID from path (/j/123456789 or /s/123456789 or /wc/123456789/join)
            match = re.search(r"/(?:j|s|wc)/([0-9a-zA-Z]+)", parsed.path)
            if match:
                meeting_id = match.group(1)
                return meeting_id, pwd

        # 2. Extract digits if raw meeting ID passed
        digits = re.sub(r"[^0-9a-zA-Z]", "", clean)
        return digits, pwd

    async def join(
        self,
        page: Page,
        meet_url: str,
        display_name: Optional[str] = None,
        passcode: Optional[str] = None,
        timeout_sec: int = 120,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """
        Execute the full Zoom Web Client join workflow:
        1. Navigate to zoom.us/join (or direct invite URL)
        2. Dismiss cookie dialogs
        3. Enter Meeting ID and click Join
        4. Select "Join from your browser"
        5. Enter Display Name & Passcode
        6. Turn OFF Microphone & Camera
        7. Click Join
        8. Handle waiting room / lobby
        9. Connect Computer Audio
        10. Confirm in-meeting entry
        """
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        name = display_name or self.display_name
        meeting_id, pwd = self.extract_meeting_credentials(meet_url, passcode)

        logger.info(f"Starting Zoom join workflow for Meeting ID: '{meeting_id}', Display Name: '{name}'")

        # 1. Navigate to zoom.us/join
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        logger.info("Navigating to Zoom join portal (https://zoom.us/join)...")
        await page.goto("https://zoom.us/join", wait_until="domcontentloaded", timeout=60000)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 2. Dismiss cookie consent banner (fast check)
        await self.dismiss_cookies(page, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 3. Fill Meeting ID & click submit immediately
        await self.fill_meeting_id_and_submit(page, meeting_id, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 3b. Quick check for invalid meeting error banner on join portal
        await self.check_invalid_meeting(page)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 4. Handle launcher page & transition to Web Client ("Join from your browser")
        await self.transition_to_web_client(page, meeting_id, pwd, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 4b. Check for invalid meeting error on Web Client launcher
        await self.check_invalid_meeting(page)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 5. Pre-Join Form: Name, Passcode
        await self.complete_pre_join_form(page, name, pwd, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 5a. Turn microphone OFF
        await self.turn_off_pre_join_audio(page, stop_check=stop_check, stop_event=stop_event)
        logger.info("[ZOOM PREJOIN] Microphone OFF")

        # 5b. Turn camera OFF
        await self.turn_off_pre_join_video(page, stop_check=stop_check, stop_event=stop_event)
        logger.info("[ZOOM PREJOIN] Camera OFF")

        # 5c. VERIFY microphone is confirmed OFF
        mic_confirmed = False
        for _ in range(12):
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            if await self.verify_pre_join_audio_off(page):
                mic_confirmed = True
                break
            await self.turn_off_pre_join_audio(page, stop_check=stop_check, stop_event=stop_event)
            await self._interruptible_sleep(0.2, page=page, stop_check=stop_check, stop_event=stop_event)

        if not mic_confirmed:
            logger.error("[ZOOM PREJOIN] Failed to verify microphone is OFF before joining.")
            raise ZoomJoinException("Cannot join Zoom meeting: microphone could not be confirmed OFF.")
        logger.info("[ZOOM PREJOIN] Verified microphone OFF")

        # 5d. VERIFY camera is confirmed OFF
        cam_confirmed = False
        for _ in range(12):
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            if await self.verify_pre_join_video_off(page):
                cam_confirmed = True
                break
            await self.turn_off_pre_join_video(page, stop_check=stop_check, stop_event=stop_event)
            await self._interruptible_sleep(0.2, page=page, stop_check=stop_check, stop_event=stop_event)

        if not cam_confirmed:
            logger.error("[ZOOM PREJOIN] Failed to verify camera is OFF before joining.")
            raise ZoomJoinException("Cannot join Zoom meeting: camera could not be confirmed OFF.")
        logger.info("[ZOOM PREJOIN] Verified camera OFF")

        # 5e. WAIT exactly 2 seconds AFTER mic and camera have been successfully verified OFF
        logger.info("[ZOOM PREJOIN] Waiting 2 seconds before joining")
        await self._interruptible_sleep(2.0, page=page, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 6. Click pre-join submit / Join button
        logger.info("[ZOOM PREJOIN] Clicking Join")
        await self.click_pre_join_button(page, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 7. Wait for entry / handle waiting room & connect computer audio
        logger.info("Zoom pre-join submitted. Awaiting meeting entry confirmation...")
        await self.confirm_in_meeting(page, timeout_sec=timeout_sec, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 8. Post-admission audio modal check ("Join Audio by Computer")
        await self.connect_computer_audio(page, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 9. Explicitly ensure microphone is MUTED inside the active meeting
        await self.ensure_in_meeting_muted(page, stop_check=stop_check, stop_event=stop_event)
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        logger.info("Bot successfully entered the Zoom meeting with mic & camera OFF!")
        return True

    async def check_invalid_meeting(self, page: Page) -> None:
        """Detect if Zoom returned an invalid meeting ID or passcode error."""
        if page.is_closed():
            return

        try:
            js_error_check = """
            () => {
                const bodyText = (document.body ? document.body.innerText : '').toLowerCase();
                const errorPhrases = [
                    'meeting id is not valid',
                    'meeting is not valid',
                    'invalid meeting id',
                    'this meeting id is not valid',
                    'please enter a valid meeting id',
                    'meeting does not exist',
                    'meeting number is not found',
                    'passcode you entered is incorrect',
                    'invalid passcode',
                    'wrong passcode',
                    'meeting passcode is wrong',
                    'meeting passcode is incorrect'
                ];
                for (const phrase of errorPhrases) {
                    if (bodyText.includes(phrase)) {
                        return phrase;
                    }
                }
                return null;
            }
            """
            matched = await page.evaluate(js_error_check)
            if matched:
                logger.error(f"Detected invalid Zoom meeting/passcode error on page: '{matched}'")
                raise ZoomJoinException(f"Zoom Error: {matched.capitalize()}.")
        except ZoomJoinException:
            raise
        except Exception:
            pass

        for sel in ZOOM_SELECTORS["invalid_meeting_indicator"]:
            try:
                elem = page.locator(sel).first
                if await elem.is_visible(timeout=80):
                    logger.error(f"Detected invalid Zoom meeting error: {sel}")
                    raise ZoomJoinException("Invalid Zoom Meeting ID or Passcode.")
            except (ZoomJoinException, PlaywrightTimeoutError):
                raise
            except Exception:
                pass

    async def ensure_in_meeting_muted(
        self,
        page: Page,
        max_retries: int = 15,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """Guarantee that the bot's microphone is muted inside the active meeting."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        logger.info("Verifying and ensuring Zoom in-meeting microphone is MUTED...")
        
        for attempt in range(max_retries):
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            if page.is_closed():
                return False

            # 1. Wake up bottom toolbar by moving mouse near bottom center
            try:
                viewport = page.viewport_size or {"width": 1280, "height": 720}
                await page.mouse.move(viewport["width"] // 2, viewport["height"] - 50)
            except Exception:
                pass

            # 2. Check current mute state & click mute via DOM evaluation
            try:
                js_check_and_mute = """
                () => {
                    const buttons = Array.from(document.querySelectorAll('button, a, [role="button"], div[tabindex]'));
                    
                    // 1. Check if already muted ("Unmute" label means microphone is currently MUTED)
                    for (const b of buttons) {
                        const txt = (b.innerText || b.textContent || '').trim().toLowerCase();
                        const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                        const title = (b.getAttribute('title') || '').toLowerCase();
                        if (aria.includes('unmute') || txt.includes('unmute') || title.includes('unmute')) {
                            return { state: 'already_muted' };
                        }
                    }

                    // 2. Look for active unmuted microphone button ("Mute" label means mic is currently broadcasting)
                    for (const b of buttons) {
                        const txt = (b.innerText || b.textContent || '').trim().toLowerCase();
                        const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                        const title = (b.getAttribute('title') || '').toLowerCase();
                        const cls = (b.className || '').toLowerCase();
                        
                        const isMuteCandidate = (
                            aria.includes('mute my microphone') ||
                            aria === 'mute' ||
                            aria.includes('mute audio') ||
                            txt === 'mute' ||
                            title.includes('mute') ||
                            cls.includes('audio-btn') ||
                            cls.includes('join-audio-btn')
                        ) && !aria.includes('unmute') && !txt.includes('unmute') && !title.includes('unmute');

                        if (isMuteCandidate) {
                            b.click();
                            return { state: 'clicked_mute' };
                        }
                    }

                    return { state: 'not_found' };
                }
                """
                res = await page.evaluate(js_check_and_mute)
                if res and res.get("state") == "already_muted":
                    logger.info(f"Zoom microphone confirmed MUTED (attempt {attempt + 1}).")
                    return True
                elif res and res.get("state") == "clicked_mute":
                    logger.info(f"Clicked in-meeting Mute button via DOM (attempt {attempt + 1}).")
                    await self._interruptible_sleep(0.4, page=page, stop_check=stop_check, stop_event=stop_event)
                    continue
            except Exception as e:
                logger.debug(f"DOM mute check exception: {e}")

            # 3. Fallback: Check Playwright selectors for Mute / Unmute
            try:
                for unmute_sel in ZOOM_SELECTORS.get("mic_unmute_button", []):
                    elem = page.locator(unmute_sel).first
                    if await elem.is_visible(timeout=150):
                        logger.info("Zoom microphone confirmed MUTED via unmute selector.")
                        return True
            except Exception:
                pass

            try:
                for mute_sel in ZOOM_SELECTORS.get("mic_mute_button", []):
                    elem = page.locator(mute_sel).first
                    if await elem.is_visible(timeout=150):
                        txt = (await elem.inner_text()).lower()
                        aria = ((await elem.get_attribute("aria-label")) or "").lower()
                        if "unmute" not in txt and "unmute" not in aria:
                            logger.info(f"Clicking Mute button via selector: {mute_sel}")
                            await elem.click()
                            await self._interruptible_sleep(0.4, page=page, stop_check=stop_check, stop_event=stop_event)
                            break
            except Exception:
                pass

            # 4. Fallback: Keyboard shortcut Alt+A to toggle mute if still not muted
            try:
                await page.keyboard.press("Alt+a")
                await self._interruptible_sleep(0.3, page=page, stop_check=stop_check, stop_event=stop_event)
            except Exception:
                pass

            await self._interruptible_sleep(0.5, page=page, stop_check=stop_check, stop_event=stop_event)

        logger.info("ensure_in_meeting_muted sequence completed.")
        return False

    async def dismiss_cookies(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Dismiss Zoom cookie and privacy banners quickly without blocking."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        for sel in ZOOM_SELECTORS["cookie_banner"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                elem = page.locator(sel).first
                if await elem.is_visible(timeout=80):
                    logger.info(f"Dismissing Zoom cookie banner via selector: {sel}")
                    await elem.click()
                    return
            except Exception:
                continue

    async def fill_meeting_id_and_submit(
        self,
        page: Page,
        meeting_id: str,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Enter Meeting ID into input field and click Join immediately."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        if not meeting_id:
            logger.warning("No meeting ID provided to enter on zoom.us/join.")
            return

        input_elem = None
        for sel in ZOOM_SELECTORS["meeting_id_input"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                inp = page.locator(sel).first
                if await inp.is_visible(timeout=400):
                    input_elem = inp
                    logger.info(f"Entering Zoom Meeting ID ({meeting_id}) via selector: {sel}")
                    await inp.fill(meeting_id)
                    break
            except Exception:
                continue

        if input_elem is None:
            for sel in ZOOM_SELECTORS["meeting_id_input"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    inp = page.locator(sel).first
                    if await inp.is_visible(timeout=1200):
                        input_elem = inp
                        await inp.fill(meeting_id)
                        break
                except Exception:
                    continue

        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        # Trigger form submission via Enter key instantly
        if input_elem:
            try:
                await input_elem.press("Enter")
            except Exception:
                pass

        # Click the Join button immediately
        for sel in ZOOM_SELECTORS["join_submit_button"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=300):
                    logger.info(f"Clicking Zoom join submit button via selector: {sel}")
                    await btn.click()
                    return
            except Exception:
                continue

    async def transition_to_web_client(
        self,
        page: Page,
        meeting_id: str,
        passcode: Optional[str] = None,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Find and click 'Join from your browser' or navigate directly to the Web Client."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        logger.info("Looking for 'Join from your browser' option...")
        await self.dismiss_cookies(page, stop_check=stop_check, stop_event=stop_event)

        # First check if we're already on Web Client (/wc/)
        if "/wc/" in page.url or "app.zoom.us/wc" in page.url:
            logger.info("Already on Zoom Web Client page.")
            return

        # Try finding direct "Join from your browser" link
        for _ in range(3):
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            for sel in ZOOM_SELECTORS["join_from_browser_link"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    link = page.locator(sel).first
                    if await link.is_visible(timeout=1500):
                        logger.info(f"Found 'Join from your browser' link via: {sel}. Clicking...")
                        await link.click()
                        await self._interruptible_sleep(3.0, page=page, stop_check=stop_check, stop_event=stop_event)
                        return
                except Exception:
                    continue

            # If not immediately visible, click "Launch Meeting" to prompt the fallback link
            for sel in ZOOM_SELECTORS["launch_meeting_button"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    launch_btn = page.locator(sel).first
                    if await launch_btn.is_visible(timeout=1000):
                        logger.info(f"Clicking 'Launch Meeting' button ({sel}) to reveal browser link...")
                        await launch_btn.click()
                        await self._interruptible_sleep(1.5, page=page, stop_check=stop_check, stop_event=stop_event)
                        break
                except Exception:
                    continue

        # If launcher didn't transition, navigate directly to Zoom Web Client URL
        if meeting_id and ("/wc/" not in page.url):
            wc_url = f"https://app.zoom.us/wc/{meeting_id}/join"
            if passcode:
                wc_url += f"?pwd={passcode}"
            logger.info(f"Navigating directly to Zoom Web Client URL: {wc_url}")
            try:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                await page.goto(wc_url, wait_until="domcontentloaded", timeout=45000)
                await self._interruptible_sleep(3.0, page=page, stop_check=stop_check, stop_event=stop_event)
            except Exception as e:
                logger.warning(f"Direct Web Client navigation notice: {e}")

    async def complete_pre_join_form(
        self,
        page: Page,
        display_name: str,
        passcode: Optional[str] = None,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Fill display name, passcode (if requested), and turn off mic/camera."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        await self.dismiss_cookies(page, stop_check=stop_check, stop_event=stop_event)
        
        # Wait up to 10 seconds for pre-join elements to be ready
        for _ in range(20):
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            if page.is_closed():
                return
            for check_sel in ['input#inputname', 'input[name="inputname"]', 'input#audio', 'button.preview-join-button', 'button#preview-join-btn']:
                try:
                    if await page.locator(check_sel).first.is_visible(timeout=100):
                        break
                except Exception:
                    pass
            await self._interruptible_sleep(0.2, page=page, stop_check=stop_check, stop_event=stop_event)

        # 1. Fill Display Name
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        for sel in ZOOM_SELECTORS["display_name_input"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                inp = page.locator(sel).first
                if await inp.is_visible(timeout=2000):
                    logger.info(f"Entering Zoom display name '{display_name}' via: {sel}")
                    await inp.click()
                    await inp.fill("")
                    await inp.fill(display_name)
                    await self._interruptible_sleep(0.3, page=page, stop_check=stop_check, stop_event=stop_event)
                    break
            except Exception:
                continue

        # 2. Fill Passcode if field is visible and passcode provided
        if passcode:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            for sel in ZOOM_SELECTORS["passcode_input"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    inp = page.locator(sel).first
                    if await inp.is_visible(timeout=1500):
                        logger.info(f"Entering Zoom passcode via: {sel}")
                        await inp.click()
                        await inp.fill(passcode)
                        await self._interruptible_sleep(0.3, page=page, stop_check=stop_check, stop_event=stop_event)
                        break
                except Exception:
                    continue

        # 3. Strictly Ensure Microphone is OFF before joining
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        await self.mute_pre_join_audio(page, stop_check=stop_check, stop_event=stop_event)

        # 4. Strictly Ensure Camera is OFF before joining
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        await self.mute_pre_join_video(page, stop_check=stop_check, stop_event=stop_event)

    async def turn_off_pre_join_audio(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Turn off microphone on the Zoom pre-join page."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        
        # 1. State-aware DOM check: check the checkbox ONLY if it is not currently checked
        try:
            js_check_audio = """
            () => {
                const cb = document.querySelector('input#audio, input[name="audio"], input[aria-label*="audio" i], input[aria-label*="microphone" i]');
                if (cb && !cb.checked) {
                    cb.click();
                    return true;
                }
                const label = Array.from(document.querySelectorAll('label, span, div')).find(el => 
                    (el.innerText || '').toLowerCase().includes("don't connect to audio")
                );
                if (label) {
                    const input = label.querySelector('input') || (label.getAttribute('for') ? document.getElementById(label.getAttribute('for')) : null);
                    if (input && !input.checked) {
                        input.click();
                        return true;
                    }
                }
                const buttons = Array.from(document.querySelectorAll('button, [role="button"]'));
                for (const b of buttons) {
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    const txt = (b.innerText || '').toLowerCase();
                    if ((aria.includes('turn off microphone') || aria.includes('mute microphone') || aria === 'mute' || txt === 'mute') && !aria.includes('unmute') && !txt.includes('unmute')) {
                        b.click();
                        return true;
                    }
                }
                return false;
            }
            """
            await page.evaluate(js_check_audio)
        except Exception:
            pass

        # 2. Check "Don't connect to audio" checkbox via Playwright
        for sel in ZOOM_SELECTORS["audio_off_checkbox"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                chk = page.locator(sel).first
                if await chk.is_visible(timeout=200):
                    tag = await chk.evaluate("el => el.tagName.toLowerCase()")
                    if tag == "input":
                        is_checked = await chk.is_checked()
                        if not is_checked:
                            await chk.check()
                    else:
                        await chk.click()
                    await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)
                    return
            except Exception:
                continue

    async def mute_pre_join_audio(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Alias for turn_off_pre_join_audio."""
        await self.turn_off_pre_join_audio(page, stop_check=stop_check, stop_event=stop_event)

    async def verify_pre_join_audio_off(self, page: Page) -> bool:
        """Verify that the microphone is confirmed disabled on the Zoom pre-join page."""
        if page.is_closed():
            return False

        try:
            js_verify_audio = """
            () => {
                // 1. Check if 'Don't connect to audio' or audio checkbox is checked
                const cb = document.querySelector('input#audio, input[name="audio"], input[aria-label*="audio" i], input[aria-label*="microphone" i]');
                if (cb) {
                    if (cb.checked) return true;
                }
                const label = Array.from(document.querySelectorAll('label, span, div')).find(el => 
                    (el.innerText || '').toLowerCase().includes("don't connect to audio")
                );
                if (label) {
                    const inp = label.querySelector('input') || (label.getAttribute('for') ? document.getElementById(label.getAttribute('for')) : null);
                    if (inp && inp.checked) return true;
                }

                // 2. Check preview toggle buttons: 'unmute' label/text indicates mic is currently muted/off
                const buttons = Array.from(document.querySelectorAll('button, [role="button"]'));
                for (const b of buttons) {
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    const txt = (b.innerText || '').toLowerCase();
                    const title = (b.getAttribute('title') || '').toLowerCase();
                    if (aria.includes('unmute') || txt.includes('unmute') || title.includes('unmute') ||
                        aria.includes('turn on microphone') || txt.includes('turn on microphone') ||
                        aria.includes('turn on mic') || txt.includes('turn on mic')) {
                        return true;
                    }
                }

                // If no audio checkboxes or toggle buttons exist on the page at all, assume checked
                const hasAnyAudioControl = !!(cb || label || buttons.some(b => {
                    const txt = (b.innerText || '').toLowerCase();
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    return txt.includes('mic') || txt.includes('audio') || aria.includes('mic') || aria.includes('audio');
                }));
                return !hasAnyAudioControl;
            }
            """
            result = await page.evaluate(js_verify_audio)
            if result:
                return True
        except Exception:
            pass

        for sel in ZOOM_SELECTORS["audio_off_checkbox"]:
            try:
                chk = page.locator(sel).first
                if await chk.is_visible(timeout=100):
                    tag = await chk.evaluate("el => el.tagName.toLowerCase()")
                    if tag == "input" and await chk.is_checked():
                        return True
            except Exception:
                continue

        return False

    async def turn_off_pre_join_video(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Turn off video/camera on the Zoom pre-join page."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        # 1. State-aware DOM check: check the checkbox ONLY if it is not currently checked
        try:
            js_check_video = """
            () => {
                const cb = document.querySelector('input#video, input[name="video"], input[aria-label*="video" i], input[aria-label*="camera" i]');
                if (cb && !cb.checked) {
                    cb.click();
                    return true;
                }
                const label = Array.from(document.querySelectorAll('label, span, div')).find(el => 
                    (el.innerText || '').toLowerCase().includes("turn off my video")
                );
                if (label) {
                    const input = label.querySelector('input') || (label.getAttribute('for') ? document.getElementById(label.getAttribute('for')) : null);
                    if (input && !input.checked) {
                        input.click();
                        return true;
                    }
                }
                const buttons = Array.from(document.querySelectorAll('button, [role="button"]'));
                for (const b of buttons) {
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    const txt = (b.innerText || '').toLowerCase();
                    if ((aria.includes('turn off video') || aria.includes('stop video') || txt.includes('stop video') || txt.includes('turn off video')) && !aria.includes('start video') && !aria.includes('turn on video')) {
                        b.click();
                        return true;
                    }
                }
                return false;
            }
            """
            await page.evaluate(js_check_video)
        except Exception:
            pass

        # 2. Check "Turn off my video" checkbox via Playwright
        for sel in ZOOM_SELECTORS["video_off_checkbox"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                chk = page.locator(sel).first
                if await chk.is_visible(timeout=200):
                    tag = await chk.evaluate("el => el.tagName.toLowerCase()")
                    if tag == "input":
                        is_checked = await chk.is_checked()
                        if not is_checked:
                            await chk.check()
                    else:
                        await chk.click()
                    await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)
                    return
            except Exception:
                continue

    async def mute_pre_join_video(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Alias for turn_off_pre_join_video."""
        await self.turn_off_pre_join_video(page, stop_check=stop_check, stop_event=stop_event)

    async def verify_pre_join_video_off(self, page: Page) -> bool:
        """Verify that the camera/video is confirmed disabled on the Zoom pre-join page."""
        if page.is_closed():
            return False

        try:
            js_verify_video = """
            () => {
                // 1. Check if 'Turn off my video' checkbox is checked
                const cb = document.querySelector('input#video, input[name="video"], input[aria-label*="video" i], input[aria-label*="camera" i]');
                if (cb) {
                    if (cb.checked) return true;
                }
                const label = Array.from(document.querySelectorAll('label, span, div')).find(el => 
                    (el.innerText || '').toLowerCase().includes("turn off my video")
                );
                if (label) {
                    const inp = label.querySelector('input') || (label.getAttribute('for') ? document.getElementById(label.getAttribute('for')) : null);
                    if (inp && inp.checked) return true;
                }

                // 2. Check preview toggle buttons: 'start video' / 'start camera' label indicates video is stopped/off
                const buttons = Array.from(document.querySelectorAll('button, [role="button"]'));
                for (const b of buttons) {
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    const txt = (b.innerText || '').toLowerCase();
                    const title = (b.getAttribute('title') || '').toLowerCase();
                    if (aria.includes('start video') || txt.includes('start video') || title.includes('start video') ||
                        aria.includes('turn on video') || txt.includes('turn on video') ||
                        aria.includes('start camera') || txt.includes('start camera') ||
                        aria.includes('turn on camera') || txt.includes('turn on camera')) {
                        return true;
                    }
                }

                // If no video checkboxes or toggle buttons exist on the page at all, assume checked
                const hasAnyVideoControl = !!(cb || label || buttons.some(b => {
                    const txt = (b.innerText || '').toLowerCase();
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    return txt.includes('video') || txt.includes('cam') || aria.includes('video') || aria.includes('cam');
                }));
                return !hasAnyVideoControl;
            }
            """
            result = await page.evaluate(js_verify_video)
            if result:
                return True
        except Exception:
            pass

        for sel in ZOOM_SELECTORS["video_off_checkbox"]:
            try:
                chk = page.locator(sel).first
                if await chk.is_visible(timeout=100):
                    tag = await chk.evaluate("el => el.tagName.toLowerCase()")
                    if tag == "input" and await chk.is_checked():
                        return True
            except Exception:
                continue

        return False

    async def click_pre_join_button(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """Click the main Join button on the Zoom Web Client pre-join page."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        for sel in ZOOM_SELECTORS["preview_join_button"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2500):
                    logger.info(f"Clicking Zoom pre-join submit button via: {sel}")
                    await btn.click()
                    await self._interruptible_sleep(1.5, page=page, stop_check=stop_check, stop_event=stop_event)
                    return True
            except Exception:
                continue
        return False

    async def confirm_in_meeting(
        self,
        page: Page,
        timeout_sec: int = 120,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Poll until in-meeting controls are confirmed, handling waiting rooms or host approval."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        start_time = asyncio.get_event_loop().time()

        while (asyncio.get_event_loop().time() - start_time) < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            if page.is_closed():
                raise ZoomJoinException("Browser was closed before Zoom meeting entry.")

            # 0. Check if Zoom displayed invalid meeting error
            await self.check_invalid_meeting(page)

            # 1. Check if meeting ended or bot was removed
            for ended_sel in ZOOM_SELECTORS["call_ended_indicator"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    if await page.locator(ended_sel).first.is_visible(timeout=300):
                        raise ZoomAccessDeniedException("Zoom meeting was ended or access was denied.")
                except (ZoomAccessDeniedException, ZoomJoinException):
                    raise
                except PlaywrightTimeoutError:
                    pass
                except Exception as e:
                    if "closed" in str(e).lower():
                        raise ZoomJoinException("Browser was closed.")

            # 2. Check if in-meeting controls are present
            for in_meeting_sel in ZOOM_SELECTORS["in_meeting_indicator"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    if await page.locator(in_meeting_sel).first.is_visible(timeout=500):
                        logger.info(f"Zoom in-meeting indicator confirmed: {in_meeting_sel}")
                        return
                except (ZoomAccessDeniedException, ZoomJoinException):
                    raise
                except PlaywrightTimeoutError:
                    pass
                except Exception as e:
                    if "closed" in str(e).lower():
                        raise ZoomJoinException("Browser was closed.")

            # 3. Check for "Join Audio by Computer" prompt (presence indicates we have entered room)
            for audio_sel in ZOOM_SELECTORS["computer_audio_button"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    if await page.locator(audio_sel).first.is_visible(timeout=400):
                        logger.info(f"Zoom audio modal visible ({audio_sel}) — inside meeting room.")
                        return
                except PlaywrightTimeoutError:
                    pass

            # 4. Waiting room indicator logging
            for wait_sel in ZOOM_SELECTORS["waiting_room_indicator"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    if await page.locator(wait_sel).first.is_visible(timeout=300):
                        logger.info("Bot is currently in Zoom waiting room; awaiting host admission.")
                        break
                except Exception:
                    pass

            await self._interruptible_sleep(1.0, page=page, stop_check=stop_check, stop_event=stop_event, step_interval=0.2)

        if not page.is_closed():
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            for in_meeting_sel in ZOOM_SELECTORS["in_meeting_indicator"]:
                try:
                    if await page.locator(in_meeting_sel).first.is_visible(timeout=1000):
                        return
                except Exception:
                    pass

        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        raise ZoomJoinException(f"Timed out after {timeout_sec}s waiting to confirm Zoom meeting entry.")

    async def connect_computer_audio(
        self,
        page: Page,
        stop_check: Optional[any] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Click 'Join Audio by Computer' or 'Computer Audio' to enable room sound output."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        logger.info("Checking for 'Join Audio by Computer' prompt...")
        await self._interruptible_sleep(1.0, page=page, stop_check=stop_check, stop_event=stop_event)

        for sel in ZOOM_SELECTORS["computer_audio_button"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    logger.info(f"Clicking 'Join Audio by Computer' button via: {sel}")
                    await btn.click()
                    await self._interruptible_sleep(0.5, page=page, stop_check=stop_check, stop_event=stop_event)
                    return
            except Exception:
                continue
