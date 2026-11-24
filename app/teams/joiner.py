"""Microsoft Teams Web Client automated joining sequence."""
import asyncio
from datetime import datetime
import logging
import re
from typing import Optional, Callable, Dict, Any, Tuple, List
from urllib.parse import urlparse
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from app.config import settings
from app.teams.selectors import TEAMS_SELECTORS

logger = logging.getLogger(__name__)


class TeamsJoinException(Exception):
    """Base exception for Teams joining errors."""
    pass


class TeamsAccessDeniedException(TeamsJoinException):
    """Raised when host rejects the bot or entry is denied."""
    pass


class TeamsStoppedException(TeamsJoinException):
    """Raised when Teams joining is cancelled/aborted due to user Stop Bot request."""
    pass


class TeamsJoiner:
    """Handles the Microsoft Teams Web Client automated guest joining sequence."""

    def __init__(self, display_name: Optional[str] = None):
        self.display_name = display_name or settings.bot_display_name

    def _check_stop(
        self,
        page: Optional[Page] = None,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Check if join sequence has been aborted by user stop or closed page."""
        if stop_check and callable(stop_check) and stop_check():
            logger.info("Teams join interrupted by stop request.")
            raise TeamsStoppedException("Teams joining aborted: Stop Bot was requested.")
        if stop_event and stop_event.is_set():
            logger.info("Teams join interrupted by stop event.")
            raise TeamsStoppedException("Teams joining aborted: Stop Bot was requested.")
        if page:
            try:
                closed = page.is_closed()
                if closed is True:
                    raise TeamsStoppedException("Browser page was closed during Teams join sequence.")
            except TeamsStoppedException:
                raise
            except Exception:
                pass

    async def _interruptible_sleep(
        self,
        seconds: float,
        page: Optional[Page] = None,
        stop_check: Optional[Callable[[], bool]] = None,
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

    @staticmethod
    def _is_launcher_url(url: str) -> bool:
        """Check if a URL represents a Teams desktop app launcher page."""
        if not url:
            return False
        lower = str(url).lower()
        return (
            "/dl/launcher/" in lower
            or "launcher.html" in lower
            or "/launcher" in lower
            or "teams.microsoft.com/dl/launcher" in lower
            or "teams.live.com/dl/launcher" in lower
        )

    async def _handle_web_launcher(
        self,
        page: Page,
        timeout_sec: float = 10.0,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Handle Teams desktop app prompt and select web client ('Continue on this browser')."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        
        # 1. Bring page to front and dismiss any potential native external protocol modal by sending Escape
        try:
            if hasattr(page, "bring_to_front"):
                bf_res = page.bring_to_front()
                if asyncio.iscoroutine(bf_res) or hasattr(bf_res, "__await__"):
                    await bf_res
        except Exception:
            pass

        try:
            if hasattr(page, "keyboard") and hasattr(page.keyboard, "press"):
                res = page.keyboard.press("Escape")
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    await res
        except Exception:
            pass

        current_url = getattr(page, "url", "") or ""
        page_title = ""
        try:
            if hasattr(page, "title"):
                title_res = page.title()
                page_title = await title_res if (asyncio.iscoroutine(title_res) or hasattr(title_res, "__await__")) else str(title_res)
        except Exception:
            pass

        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        logger.info(f"[TEAMS LAUNCHER] [{ts}] Diagnostics - URL: '{current_url}', Title: '{page_title}'")
        logger.info("[TEAMS LAUNCHER] Checking for web launcher prompts...")

        start_time = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start_time < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            current_url = getattr(page, "url", "") or ""

            # Explicit check: If current page is NOT a launcher page, check if prejoin is visible
            if not self._is_launcher_url(current_url):
                prejoin_bypass_selectors = [
                    "input[placeholder*='Type your name' i]",
                    "input[placeholder*='your name' i]",
                    "input[data-tid='prejoin-display-name-input']",
                    "button:has-text('Join now')",
                    "button[data-tid='prejoin-join-button']",
                    "h1:has-text('Microsoft Teams meeting')",
                    "h2:has-text('Microsoft Teams meeting')",
                ] + TEAMS_SELECTORS["in_meeting_indicators"]

                for pj_sel in prejoin_bypass_selectors:
                    try:
                        pj_loc = page.locator(pj_sel).first
                        if await pj_loc.is_visible(timeout=50):
                            logger.info(
                                f"[TEAMS LAUNCHER] Pre-join/In-meeting element visible ({pj_sel}) on non-launcher URL '{current_url}'. "
                                f"Bypassing launcher click."
                            )
                            return
                    except Exception:
                        pass

            # Scan for launcher buttons
            matched_btn = None
            matched_sel = None
            for sel in TEAMS_SELECTORS["web_launcher_buttons"]:
                self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
                try:
                    btn = page.locator(sel).first
                    if await btn.is_visible(timeout=100):
                        matched_btn = btn
                        matched_sel = sel
                        break
                except Exception:
                    continue

            # Role-based text match fallback
            if not matched_btn:
                for role in ["button", "link"]:
                    try:
                        if hasattr(page, "get_by_role"):
                            role_candidate = page.get_by_role(
                                role,
                                name=re.compile(r"Continue on this browser|Join on the web", re.I),
                            ).first
                            if await role_candidate.is_visible(timeout=100):
                                matched_btn = role_candidate
                                matched_sel = f"get_by_role('{role}', name='Continue on this browser')"
                                break
                    except Exception:
                        pass

            if matched_btn:
                is_disabled = False
                try:
                    is_disabled = await matched_btn.is_disabled()
                except Exception:
                    pass

                btn_text = ""
                try:
                    btn_text = (await matched_btn.text_content() or "").strip()
                except Exception:
                    pass

                ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                logger.info(
                    f"[TEAMS LAUNCHER] [{ts}] Found matching web client selector: '{matched_sel}' "
                    f"(text='{btn_text}', enabled={not is_disabled}). Activating non-blocking click..."
                )

                activation_time = asyncio.get_event_loop().time()

                # Activate strictly ONCE via dispatch_event or click (non-blocking)
                try:
                    if hasattr(matched_btn, "dispatch_event"):
                        dev_res = matched_btn.dispatch_event("click")
                        if asyncio.iscoroutine(dev_res) or hasattr(dev_res, "__await__"):
                            await dev_res
                    elif hasattr(matched_btn, "click"):
                        c_res = matched_btn.click(timeout=1000)
                        if asyncio.iscoroutine(c_res) or hasattr(c_res, "__await__"):
                            await c_res
                except Exception as e:
                    logger.debug(f"[TEAMS LAUNCHER] Click activation notice: {e}")

                # Monitor page transition with 100ms polling, max 10.0s
                start_monitor = asyncio.get_event_loop().time()
                last_logged_url = ""
                while asyncio.get_event_loop().time() - start_monitor < 10.0:
                    await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)
                    post_url = getattr(page, "url", "") or ""

                    if post_url != last_logged_url:
                        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                        logger.info(f"[TEAMS LAUNCHER] [{ts}] URL transition observed: '{post_url}'")
                        last_logged_url = post_url

                    # Check if transitioned away from launcher URL to light-meetings or v2 or prejoin
                    if not self._is_launcher_url(post_url):
                        if "/light-meetings/" in post_url.lower() or "/v2/" in post_url.lower():
                            elapsed = asyncio.get_event_loop().time() - activation_time
                            ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                            logger.info(
                                f"[TEAMS LAUNCHER] [{ts}] Transition confirmed to web client URL: '{post_url}' in {elapsed:.2f}s"
                            )
                            return

                        try:
                            if await page.locator("input[placeholder*='Type your name' i], [data-tid='prejoin-display-name-input'], button:has-text('Join now')").first.is_visible(timeout=50):
                                elapsed = asyncio.get_event_loop().time() - activation_time
                                ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                                logger.info(
                                    f"[TEAMS LAUNCHER] [{ts}] Prejoin element visible on '{post_url}' in {elapsed:.2f}s. Transition confirmed."
                                )
                                return
                        except Exception:
                            pass

                elapsed = asyncio.get_event_loop().time() - activation_time
                logger.info(f"[TEAMS LAUNCHER] Transition wait window ended ({elapsed:.2f}s). Proceeding to prejoin flow.")
                return

            await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)

        logger.info("[TEAMS LAUNCHER] Launcher check window completed. Proceeding to prejoin flow.")

    async def _wait_for_prejoin_page(
        self,
        page: Page,
        timeout_sec: float = 15.0,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """Wait for the Teams Web Client pre-join screen to render after launcher.
        
        Explicitly rejects launcher URLs (/dl/launcher/ or launcher.html).
        Requires actual prejoin DOM element (name input or join button or header) to be rendered.
        """
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        start_time = asyncio.get_event_loop().time()

        while asyncio.get_event_loop().time() - start_time < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            current_url = getattr(page, "url", "") or ""

            # Explicitly reject launcher URLs
            if self._is_launcher_url(current_url):
                logger.debug(f"[TEAMS PREJOIN] Currently on launcher URL ('{current_url}'); waiting for transition to prejoin...")
                await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)
                continue

            # Primary readiness condition: the actual guest name input rendered and visible
            primary_name_inputs = (
                "input[placeholder='Type your name'], "
                "input[placeholder*='Type your name' i], "
                "input[data-tid='prejoin-display-name-input']"
            )
            try:
                if await page.locator(primary_name_inputs).first.is_visible(timeout=80):
                    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                    logger.info(f"[TEAMS PREJOIN] [{ts}] Pre-join name input confirmed visible on URL: '{current_url}'")
                    return True
            except Exception:
                pass

            # Secondary readiness condition: confirmed prejoin indicators
            other_indicators = (
                "button:has-text('Join now'), "
                "[data-tid='prejoin-join-button'], "
                "h1:has-text('Microsoft Teams meeting'), "
                "h2:has-text('Microsoft Teams meeting')"
            )
            try:
                if await page.locator(other_indicators).first.is_visible(timeout=80):
                    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                    logger.info(f"[TEAMS PREJOIN] [{ts}] Pre-join UI indicator confirmed visible on URL: '{current_url}'")
                    return True
            except Exception:
                pass

            # Fallback across individual indicators
            for sel in TEAMS_SELECTORS["prejoin_page_indicators"]:
                try:
                    if await page.locator(sel).first.is_visible(timeout=50):
                        logger.info(f"[TEAMS PREJOIN] Pre-join screen detected ({sel}) on URL: '{current_url}'")
                        return True
                except Exception:
                    continue

            await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)

        current_url = getattr(page, "url", "") or ""
        if self._is_launcher_url(current_url):
            logger.warning(f"[TEAMS PREJOIN] Pre-join wait timed out while still on launcher page: '{current_url}'")
            return False

        logger.info("[TEAMS PREJOIN] Pre-join wait window completed; proceeding to element interactions.")
        return True

    async def _handle_display_name(
        self,
        page: Page,
        display_name: str,
        timeout_sec: float = 10.0,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Wait for guest display name input to appear and enter display name."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        matched_input = None
        matched_sel = None

        primary_selectors = [
            "input[placeholder='Type your name']",
            "input[placeholder*='Type your name' i]",
        ]
        fallback_selectors = [
            "input[aria-label*='name' i]",
            "input[data-tid='prejoin-display-name-input']",
            "input[data-tid*='name' i]",
        ]

        start_time = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start_time < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

            # 1. Primary selector check (input[placeholder="Type your name"])
            for sel in primary_selectors:
                try:
                    inp = page.locator(sel).first
                    if await inp.is_visible(timeout=80):
                        matched_input = inp
                        matched_sel = sel
                        break
                except Exception:
                    continue

            if matched_input:
                break

            # 2. Safe fallbacks only if primary not yet visible
            for sel in fallback_selectors:
                try:
                    inp = page.locator(sel).first
                    if await inp.is_visible(timeout=50):
                        matched_input = inp
                        matched_sel = sel
                        break
                except Exception:
                    continue

            if matched_input:
                break

            # 3. Role / placeholder fallback
            try:
                if hasattr(page, "get_by_role"):
                    cand = page.get_by_role("textbox", name=re.compile(r"name", re.I)).first
                    if await cand.is_visible(timeout=50):
                        matched_input = cand
                        matched_sel = "get_by_role('textbox', name='name')"
                        break
            except Exception:
                pass

            try:
                if hasattr(page, "get_by_placeholder"):
                    cand = page.get_by_placeholder(re.compile(r"Type your name|your name", re.I)).first
                    if await cand.is_visible(timeout=50):
                        matched_input = cand
                        matched_sel = "get_by_placeholder('Type your name')"
                        break
            except Exception:
                pass

            await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)

        if matched_input:
            logger.info("[TEAMS PREJOIN] Name input found")
            await matched_input.fill(display_name, timeout=2000)
            await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)

            current_val = ""
            try:
                current_val = await matched_input.input_value(timeout=500)
            except Exception:
                pass

            if display_name not in current_val and current_val != display_name:
                try:
                    await matched_input.click(timeout=500)
                    if hasattr(page, "keyboard"):
                        await page.keyboard.press("Control+A")
                        await page.keyboard.type(display_name)
                    current_val = await matched_input.input_value(timeout=500)
                except Exception:
                    pass

            if display_name in current_val or current_val == display_name:
                logger.info(f"[TEAMS PREJOIN] Name set: {display_name}")
                logger.info("[TEAMS PREJOIN] Name verified")
            else:
                logger.error(
                    f"[TEAMS PREJOIN] Name verification failed: input value is '{current_val}', expected '{display_name}'"
                )
                raise TeamsJoinException(
                    f"Failed to verify guest display name on Teams prejoin screen (got '{current_val}', expected '{display_name}')"
                )
        else:
            logger.error("[TEAMS PREJOIN] Name input not found on prejoin page within timeout.")
            raise TeamsJoinException("Guest display name input not found on Teams prejoin page")

    async def _debug_dump_media_controls(self, page: Page) -> List[Dict[str, Any]]:
        """Inspect and log the live DOM structure around visible microphone and camera controls."""
        try:
            if hasattr(page, "evaluate"):
                dump = await page.evaluate("""
                    () => {
                        const results = [];
                        const allElements = document.querySelectorAll(
                            '[data-tid*="toggle"], [data-tid*="mic"], [data-tid*="camera"], [data-tid*="video"], ' +
                            '[role="switch"], [role="checkbox"], input[type="checkbox"], button, ' +
                            '.fui-Switch, .fui-Switch__input, .fui-Switch__track, ' +
                            '[aria-label*="mic" i], [aria-label*="mute" i], [aria-label*="audio" i], ' +
                            '[aria-label*="cam" i], [aria-label*="video" i]'
                        );
                        
                        const textNodes = Array.from(document.querySelectorAll('div, span, p, label'))
                            .filter(el => {
                                const t = el.innerText || '';
                                return t.includes('Microphone') || t.includes('Camera') || t.includes('Audio');
                            });

                        const combined = Array.from(new Set([...allElements, ...textNodes])).slice(0, 30);

                        for (const el of combined) {
                            const rect = el.getBoundingClientRect();
                            const isVisible = rect.width > 0 && rect.height > 0 && window.getComputedStyle(el).visibility !== 'hidden';
                            if (!isVisible) continue;

                            const parent = el.parentElement;
                            const parentTag = parent ? parent.tagName.toLowerCase() : '';
                            const parentRole = parent ? parent.getAttribute('role') : '';
                            const parentAriaChecked = parent ? parent.getAttribute('aria-checked') : '';

                            results.push({
                                tagName: el.tagName.toLowerCase(),
                                role: el.getAttribute('role') || '',
                                ariaLabel: el.getAttribute('aria-label') || '',
                                ariaChecked: el.getAttribute('aria-checked'),
                                ariaPressed: el.getAttribute('aria-pressed'),
                                dataState: el.getAttribute('data-state'),
                                dataTid: el.getAttribute('data-tid') || '',
                                title: el.getAttribute('title') || '',
                                text: (el.innerText || '').slice(0, 80).replace(/\\s+/g, ' ').trim(),
                                className: (el.className || '').toString().slice(0, 100),
                                isChecked: typeof el.checked === 'boolean' ? el.checked : null,
                                disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
                                parentInfo: `${parentTag}[role=${parentRole}, aria-checked=${parentAriaChecked}]`,
                                outerHTML: (el.outerHTML || '').slice(0, 250).replace(/\\s+/g, ' ')
                            });
                        }
                        return results;
                    }
                """)
                return dump if isinstance(dump, list) else []
        except Exception as e:
            logger.debug(f"[TEAMS DEBUG] DOM dump error: {e}")
            return []

    async def _dump_diagnostics_and_pause(
        self,
        page: Page,
        reason: str,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        """Dumps media control DOM diagnostics and pauses 10s for visual inspection."""
        logger.info(f"[TEAMS DEBUG] Running DOM diagnostics: {reason}")
        dump = await self._debug_dump_media_controls(page)
        logger.info(f"[TEAMS DEBUG] Discovered {len(dump)} candidate media elements in DOM:")
        for idx, item in enumerate(dump):
            logger.info(
                f"[TEAMS DEBUG DOM #{idx+1}] <{item.get('tagName')}> data-tid='{item.get('dataTid')}', role='{item.get('role')}', "
                f"aria-label='{item.get('ariaLabel')}', aria-checked='{item.get('ariaChecked')}', "
                f"aria-pressed='{item.get('ariaPressed')}', isChecked={item.get('isChecked')}, "
                f"data-state='{item.get('dataState')}', text='{item.get('text')}', "
                f"class='{item.get('className')}', parent='{item.get('parentInfo')}', "
                f"html='{item.get('outerHTML')}'"
            )
        logger.warning("[TEAMS DEBUG] Media verification failed; browser kept open for 10s for DOM inspection.")
        await self._interruptible_sleep(10.0, page=page, stop_check=stop_check, stop_event=stop_event)

    async def _is_device_dropdown(self, locator) -> bool:
        """Check if locator is an audio/video device selector rather than a mute/power toggle."""
        try:
            if hasattr(locator, "evaluate"):
                res = locator.evaluate("""
                    (el) => {
                        const role = (el.getAttribute('role') || '').toLowerCase();
                        const ariaHasPopup = (el.getAttribute('aria-haspopup') || '').toLowerCase();
                        const dataTid = (el.getAttribute('data-tid') || '').toLowerCase();
                        const ariaLabel = (el.getAttribute('aria-label') || '').toLowerCase();

                        if (role === 'combobox' || role === 'listbox' || ariaHasPopup === 'listbox' || ariaHasPopup === 'menu') {
                            return true;
                        }
                        if (dataTid.includes('device') || dataTid.includes('dropdown') || dataTid.includes('chevron') || dataTid.includes('settings')) {
                            return true;
                        }
                        if (ariaLabel.includes('more options') || ariaLabel.includes('device') || ariaLabel.includes('settings')) {
                            return true;
                        }
                        return false;
                    }
                """)
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    res = await res
                if res is True:
                    return True
                if res is False:
                    return False
        except Exception:
            pass

        try:
            role = (await locator.get_attribute("role") or "").lower()
            aria_has_popup = (await locator.get_attribute("aria-haspopup") or "").lower()
            data_tid = (await locator.get_attribute("data-tid") or "").lower()
            aria_label = (await locator.get_attribute("aria-label") or "").lower()
            if role in ["combobox", "listbox"] or aria_has_popup in ["listbox", "menu"]:
                return True
            if any(k in data_tid for k in ["device", "dropdown", "chevron", "settings"]):
                return True
            if any(k in aria_label for k in ["more options", "device", "settings"]):
                return True
        except Exception:
            pass
        return False

    async def _is_clickable_toggle(self, locator) -> bool:
        """Verify locator is the actual clickable switch/button control and not a parent container or wrapper."""
        try:
            if hasattr(locator, "evaluate"):
                res = locator.evaluate("""
                    (el) => {
                        const tag = el.tagName.toLowerCase();
                        const role = (el.getAttribute('role') || '').toLowerCase();
                        const type = (el.getAttribute('type') || '').toLowerCase();
                        const ariaChecked = el.getAttribute('aria-checked');
                        const ariaPressed = el.getAttribute('aria-pressed');
                        const dataTid = (el.getAttribute('data-tid') || '').toLowerCase();
                        const className = String(el.className || '').toLowerCase();

                        // Must be an active interactive control element
                        const isSwitchOrBtn = role === 'switch' || role === 'checkbox' || role === 'button' || tag === 'button' || (tag === 'input' && (type === 'checkbox' || type === 'button'));
                        const hasToggleState = ariaChecked !== null || ariaPressed !== null || dataTid.includes('toggle') || className.includes('fui-switch');

                        if (!isSwitchOrBtn && !hasToggleState) {
                            return false; // Wrapper/container div without switch contract
                        }

                        // Explicitly reject non-toggle interactive elements (combobox, listbox, radio, textbox)
                        if (role === 'combobox' || role === 'listbox' || role === 'radio' || role === 'textbox' || type === 'radio' || type === 'text') {
                            return false;
                        }

                        return true;
                    }
                """)
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    res = await res
                if res is False:
                    return False
                if res is True:
                    return True
        except Exception:
            pass

        try:
            role = (await locator.get_attribute("role") or "").lower()
            aria_checked = await locator.get_attribute("aria-checked")
            aria_pressed = await locator.get_attribute("aria-pressed")
            if role in ["switch", "checkbox", "button"] or aria_checked is not None or aria_pressed is not None:
                return True
        except Exception:
            pass
        return True

    async def _inspect_element_state(self, locator) -> Dict[str, Any]:
        """Extract comprehensive DOM and ARIA state strictly from the target toggle element itself."""
        try:
            if hasattr(locator, "evaluate"):
                res = locator.evaluate("""
                    (el) => {
                        // Inspect the exact element referenced by locator directly (no descendant swapping)
                        const target = el;

                        const rect = target.getBoundingClientRect();
                        const style = window.getComputedStyle(target);
                        const isVisible = rect.width > 0 && rect.height > 0 && style.visibility !== 'hidden' && style.display !== 'none';

                        let ariaChecked = target.getAttribute('aria-checked');
                        let ariaPressed = target.getAttribute('aria-pressed');
                        let dataState = target.getAttribute('data-state');
                        let dataTid = target.getAttribute('data-tid') || '';
                        let isChecked = typeof target.checked === 'boolean' ? target.checked : null;

                        let ariaLabel = target.getAttribute('aria-label') || '';
                        if (!ariaLabel && target.getAttribute('aria-labelledby')) {
                            const labelEl = document.getElementById(target.getAttribute('aria-labelledby'));
                            if (labelEl) ariaLabel = labelEl.innerText || '';
                        }
                        let title = target.getAttribute('title') || '';
                        let text = (target.innerText || '').slice(0, 100);
                        let className = String(target.className || '');
                        let disabled = !!target.disabled || target.getAttribute('aria-disabled') === 'true';

                        let rowParent = target.closest('div[class*="row"], div[class*="device"], div[class*="audio"], div[class*="container"], li') || target.parentElement;
                        let rowText = rowParent ? (rowParent.innerText || '').slice(0, 150).replace(/\\s+/g, ' ').trim() : '';

                        return {
                            tagName: target.tagName.toLowerCase(),
                            role: target.getAttribute('role') || '',
                            ariaChecked,
                            ariaPressed,
                            dataState,
                            dataTid,
                            isChecked,
                            className,
                            ariaLabel,
                            title,
                            text,
                            disabled,
                            enabled: !disabled,
                            visible: isVisible,
                            boundingBox: { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) },
                            outerHTML: (target.outerHTML || '').slice(0, 300).replace(/\\s+/g, ' '),
                            rowContext: rowText
                        };
                    }
                """)
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    res = await res
                if isinstance(res, dict):
                    return res
        except Exception as e:
            logger.debug(f"[TEAMS PREJOIN] State evaluation notice: {e}")

        # Fallback to direct attribute methods on the locator itself
        aria_checked = None
        aria_pressed = None
        aria_label = ""
        text = ""
        is_dis = False
        data_tid = ""
        is_visible = False
        box = {}
        try:
            aria_checked = await locator.get_attribute("aria-checked")
            aria_pressed = await locator.get_attribute("aria-pressed")
            aria_label = await locator.get_attribute("aria-label") or ""
            data_tid = await locator.get_attribute("data-tid") or ""
            text = await locator.text_content() or ""
            is_dis = await locator.is_disabled()
            is_visible = await locator.is_visible()
            box = await locator.bounding_box() or {}
        except Exception:
            pass

        return {
            "tagName": "unknown",
            "role": "",
            "ariaChecked": aria_checked,
            "ariaPressed": aria_pressed,
            "dataState": None,
            "dataTid": data_tid,
            "isChecked": None,
            "className": "",
            "ariaLabel": aria_label,
            "title": "",
            "text": text,
            "disabled": is_dis,
            "enabled": not is_dis,
            "visible": is_visible,
            "boundingBox": box,
            "outerHTML": "",
            "rowContext": "",
        }

    async def _get_media_state(self, locator, media_type: str) -> Tuple[Optional[bool], Dict[str, Any]]:
        """
        Evaluates whether the media device is OFF (True), ON (False), or UNKNOWN (None).
        Returns (state, inspected_state_dict).
        
        Strictly determines state from explicit state-bearing attributes of the toggle:
        - aria-checked ("false" -> OFF, "true" -> ON)
        - aria-pressed (for Mute button: "true" -> OFF, "false" -> ON; for Mic/Cam button: "true" -> ON, "false" -> OFF)
        - isChecked (False -> OFF, True -> ON)
        - data-state ("unchecked"/"off"/"inactive" -> OFF, "checked"/"on"/"active" -> ON)
        - Action label semantics directly on the toggle (e.g. 'Turn off microphone' -> ON, 'Turn on microphone' -> OFF)
        - Explicit switch state classes ('fui-switch--checked' -> ON, 'fui-switch--unchecked' -> OFF)
        
        Never infers state merely from static data-tid identifier names, generic wrapper classes, or container text.
        Returns None (UNKNOWN) if state cannot be positively verified.
        """
        st = await self._inspect_element_state(locator)

        # 1. aria-checked explicitly set (standard switch / checkbox)
        if st.get("ariaChecked") is not None:
            val = str(st["ariaChecked"]).strip().lower()
            if val == "false":
                return True, st
            if val == "true":
                return False, st

        # 2. aria-pressed explicitly set (standard toggle button)
        if st.get("ariaPressed") is not None:
            val = str(st["ariaPressed"]).strip().lower()
            label_lower = (st.get("ariaLabel") or "").lower()
            # If button represents "Mute", pressed="true" means Muted (OFF)
            if "mute" in label_lower:
                if val == "true":
                    return True, st
                if val == "false":
                    return False, st
            else:
                # If button represents "Mic" or "Camera", pressed="true" means Active (ON)
                if val == "false":
                    return True, st
                if val == "true":
                    return False, st

        # 3. isChecked boolean on native input element
        if st.get("isChecked") is not None:
            return (not st["isChecked"]), st

        # 4. data-state explicitly set
        data_state = (st.get("dataState") or "").lower()
        if data_state in ["unchecked", "off", "disabled", "inactive"]:
            return True, st
        if data_state in ["checked", "on", "active"]:
            return False, st

        # 5. Action label semantics directly on toggle
        label = (st.get("ariaLabel") or "").lower()
        text = (st.get("text") or "").lower()
        title = (st.get("title") or "").lower()
        combined = f"{label} {title} {text}"

        if media_type == "mic":
            if any(w in combined for w in ["turn on microphone", "turn microphone on", "turn on mic", "turn mic on", "unmute microphone", "unmute mic", "unmute", "mic is off", "muted"]):
                return True, st
            if any(w in combined for w in ["turn off microphone", "turn microphone off", "turn off mic", "turn mic off", "mute microphone", "mute mic", "mute", "mic is on", "unmuted"]):
                return False, st
        elif media_type == "cam":
            if any(w in combined for w in ["turn on camera", "turn camera on", "start video", "turn on video", "turn video on", "camera is off", "camera off"]):
                return True, st
            if any(w in combined for w in ["turn off camera", "turn camera off", "stop video", "turn off video", "turn video off", "camera is on", "camera on"]):
                return False, st

        # 6. Explicit checked/unchecked class on switch component itself
        class_name = st.get("className", "").lower()
        if "fui-switch--checked" in class_name or "is-checked" in class_name:
            return False, st
        if "fui-switch--unchecked" in class_name or "is-unchecked" in class_name:
            return True, st

        # Otherwise: UNKNOWN (None)
        return None, st

    async def _find_mic_locator(
        self,
        page: Page,
        timeout_sec: float = 6.0,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ):
        """Find the actual microphone toggle control on Teams prejoin screen."""
        start_time = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start_time < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

            # 1. Check priority Teams data-tid & switch selectors
            for sel in TEAMS_SELECTORS["prejoin_mic_buttons"]:
                try:
                    loc = page.locator(sel).first
                    if await loc.is_visible(timeout=80):
                        if not await self._is_device_dropdown(loc) and await self._is_clickable_toggle(loc):
                            return loc, sel
                except Exception:
                    continue

            # 2. Accessible role match (switch, checkbox, button with mic name)
            for role in ["switch", "checkbox", "button"]:
                try:
                    if hasattr(page, "get_by_role"):
                        cand = page.get_by_role(role, name=re.compile(r"mic|mute|microphone", re.I)).first
                        if await cand.is_visible(timeout=80):
                            if not await self._is_device_dropdown(cand) and await self._is_clickable_toggle(cand):
                                return cand, f"get_by_role('{role}', name='mic')"
                except Exception:
                    pass

            await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)

        return None, None

    async def _find_cam_locator(
        self,
        page: Page,
        timeout_sec: float = 6.0,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ):
        """Find the actual camera toggle control on Teams prejoin screen."""
        start_time = asyncio.get_event_loop().time()
        while asyncio.get_event_loop().time() - start_time < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

            # 1. Check priority Teams data-tid & switch selectors
            for sel in TEAMS_SELECTORS["prejoin_cam_buttons"]:
                try:
                    loc = page.locator(sel).first
                    if await loc.is_visible(timeout=80):
                        if not await self._is_device_dropdown(loc) and await self._is_clickable_toggle(loc):
                            return loc, sel
                except Exception:
                    continue

            # 2. Accessible role match (switch, checkbox, button with camera name)
            for role in ["switch", "checkbox", "button"]:
                try:
                    if hasattr(page, "get_by_role"):
                        cand = page.get_by_role(role, name=re.compile(r"camera|video", re.I)).first
                        if await cand.is_visible(timeout=80):
                            if not await self._is_device_dropdown(cand) and await self._is_clickable_toggle(cand):
                                return cand, f"get_by_role('{role}', name='camera')"
                except Exception:
                    pass

            await self._interruptible_sleep(0.1, page=page, stop_check=stop_check, stop_event=stop_event)

        return None, None

    async def _ensure_mic_cam_off(
        self,
        page: Page,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """
        Verify that both microphone and camera are OFF before joining.
        If ON, toggles them OFF. Requires verified OFF for BOTH.
        If state is UNKNOWN, does NOT click and fails safely.
        """
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        logger.info("[TEAMS PREJOIN] Discovering microphone and camera controls...")

        # 1. Discover locators concurrently
        (mic_locator, mic_sel), (cam_locator, cam_sel) = await asyncio.gather(
            self._find_mic_locator(page, timeout_sec=5.0, stop_check=stop_check, stop_event=stop_event),
            self._find_cam_locator(page, timeout_sec=5.0, stop_check=stop_check, stop_event=stop_event),
        )

        # Check if mic located
        if not mic_locator:
            logger.warning("[TEAMS PREJOIN] Microphone toggle button not located on prejoin page.")
            await self._dump_diagnostics_and_pause(page, "Microphone toggle not located", stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException("Unable to find microphone toggle control on Teams prejoin page")

        # Check if cam located
        if not cam_locator:
            logger.warning("[TEAMS PREJOIN] Camera toggle button not located on prejoin page.")
            await self._dump_diagnostics_and_pause(page, "Camera toggle not located", stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException("Unable to find camera toggle control on Teams prejoin page")

        # 2. Inspect and verify Microphone
        mic_initial_state, st_mic_init = await self._get_media_state(mic_locator, "mic")
        init_mic_str = "OFF" if mic_initial_state is True else ("ON" if mic_initial_state is False else "UNKNOWN")
        logger.info(
            f"[TEAMS PREJOIN] Microphone candidate inspected: selector='{mic_sel}', "
            f"tag='{st_mic_init.get('tagName')}', outerHTML='{st_mic_init.get('outerHTML')}', "
            f"aria-label='{st_mic_init.get('ariaLabel')}', aria-checked='{st_mic_init.get('ariaChecked')}', "
            f"aria-pressed='{st_mic_init.get('ariaPressed')}', data-state='{st_mic_init.get('dataState')}', "
            f"role='{st_mic_init.get('role')}', title='{st_mic_init.get('title')}', "
            f"boundingBox={st_mic_init.get('boundingBox')}, visible={st_mic_init.get('visible')}, "
            f"enabled={st_mic_init.get('enabled')}, rowContext='{st_mic_init.get('rowContext')}'"
        )
        logger.info(f"[TEAMS PREJOIN] Microphone initial state: {init_mic_str}")

        if mic_initial_state is None:
            logger.error("[TEAMS PREJOIN] Microphone state is UNKNOWN. Will NOT click unverified control.")
            await self._dump_diagnostics_and_pause(page, "Microphone state is UNKNOWN", stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException("Unable to determine microphone state from actual Teams control")

        if mic_initial_state is False:
            # Clearly ON -> Click OFF
            logger.info("[TEAMS PREJOIN] Clicking actual microphone toggle")
            try:
                await mic_locator.click(timeout=1500)
            except Exception as e:
                logger.debug(f"[TEAMS PREJOIN] Direct click notice ({e}), dispatching click event")
                try:
                    if hasattr(mic_locator, "dispatch_event"):
                        await mic_locator.dispatch_event("click")
                except Exception:
                    pass

            # Poll up to 3s for state to become True (OFF)
            start_p = asyncio.get_event_loop().time()
            while asyncio.get_event_loop().time() - start_p < 3.0:
                await self._interruptible_sleep(0.2, page=page, stop_check=stop_check, stop_event=stop_event)
                st, _ = await self._get_media_state(mic_locator, "mic")
                if st is True:
                    break

        mic_verified_off, st_mic_final = await self._get_media_state(mic_locator, "mic")
        final_mic_str = "OFF" if mic_verified_off is True else ("ON" if mic_verified_off is False else "UNKNOWN")
        logger.info(f"[TEAMS PREJOIN] Microphone final state: {final_mic_str}")

        if mic_verified_off is True:
            logger.info("[TEAMS PREJOIN] Verified microphone OFF")
        else:
            logger.warning("[TEAMS PREJOIN] Failed to verify microphone OFF!")
            await self._dump_diagnostics_and_pause(page, "Microphone not verified OFF", stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException("Failed to verify media state: mic_off=False, cam_off=unknown")

        # 3. Inspect and verify Camera
        cam_initial_state, st_cam_init = await self._get_media_state(cam_locator, "cam")
        init_cam_str = "OFF" if cam_initial_state is True else ("ON" if cam_initial_state is False else "UNKNOWN")
        logger.info(
            f"[TEAMS PREJOIN] Camera candidate inspected: selector='{cam_sel}', "
            f"tag='{st_cam_init.get('tagName')}', outerHTML='{st_cam_init.get('outerHTML')}', "
            f"aria-label='{st_cam_init.get('ariaLabel')}', aria-checked='{st_cam_init.get('ariaChecked')}', "
            f"aria-pressed='{st_cam_init.get('ariaPressed')}', data-state='{st_cam_init.get('dataState')}', "
            f"role='{st_cam_init.get('role')}', title='{st_cam_init.get('title')}', "
            f"boundingBox={st_cam_init.get('boundingBox')}, visible={st_cam_init.get('visible')}, "
            f"enabled={st_cam_init.get('enabled')}, rowContext='{st_cam_init.get('rowContext')}'"
        )
        logger.info(f"[TEAMS PREJOIN] Camera initial state: {init_cam_str}")

        if cam_initial_state is None:
            logger.error("[TEAMS PREJOIN] Camera state is UNKNOWN. Will NOT click unverified control.")
            await self._dump_diagnostics_and_pause(page, "Camera state is UNKNOWN", stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException("Unable to determine camera state from actual Teams control")

        if cam_initial_state is False:
            # Clearly ON -> Click OFF
            logger.info("[TEAMS PREJOIN] Clicking actual camera toggle")
            try:
                await cam_locator.click(timeout=1500)
            except Exception as e:
                logger.debug(f"[TEAMS PREJOIN] Direct click notice ({e}), dispatching click event")
                try:
                    if hasattr(cam_locator, "dispatch_event"):
                        await cam_locator.dispatch_event("click")
                except Exception:
                    pass

            start_p = asyncio.get_event_loop().time()
            while asyncio.get_event_loop().time() - start_p < 3.0:
                await self._interruptible_sleep(0.2, page=page, stop_check=stop_check, stop_event=stop_event)
                st, _ = await self._get_media_state(cam_locator, "cam")
                if st is True:
                    break

        cam_verified_off, st_cam_final = await self._get_media_state(cam_locator, "cam")
        final_cam_str = "OFF" if cam_verified_off is True else ("ON" if cam_verified_off is False else "UNKNOWN")
        logger.info(f"[TEAMS PREJOIN] Camera final state: {final_cam_str}")

        if cam_verified_off is True:
            logger.info("[TEAMS PREJOIN] Verified camera OFF")
        else:
            logger.warning("[TEAMS PREJOIN] Failed to verify camera OFF!")
            await self._dump_diagnostics_and_pause(page, "Camera not verified OFF", stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException("Failed to verify media state: mic_off=True, cam_off=False")

        # 4. Mandatory exactly 2.0 second stability delay after verification
        logger.info("[TEAMS PREJOIN] Both mic and camera verified OFF. Waiting exactly 2.0s stability delay before clicking Join...")
        await self._interruptible_sleep(2.0, page=page, stop_check=stop_check, stop_event=stop_event)
        return True

    async def _click_join_button(
        self,
        page: Page,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """Click the Teams 'Join now' / 'Join meeting' button."""
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        matched_btn = None
        matched_sel = None

        for sel in TEAMS_SELECTORS["prejoin_join_buttons"]:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=500):
                    matched_btn = btn
                    matched_sel = sel
                    break
            except Exception:
                continue

        if not matched_btn:
            try:
                if hasattr(page, "get_by_role"):
                    cand = page.get_by_role("button", name=re.compile(r"Join now|Join meeting", re.I)).first
                    if await cand.is_visible(timeout=500):
                        matched_btn = cand
                        matched_sel = "get_by_role('button', name='Join now')"
            except Exception:
                pass

        if matched_btn:
            btn_text = ""
            aria_label = ""
            try:
                btn_text = (await matched_btn.text_content() or "").strip()
                aria_label = await matched_btn.get_attribute("aria-label") or ""
            except Exception:
                pass

            # If button is currently disabled, wait up to 5s for validation to clear
            start_poll = asyncio.get_event_loop().time()
            while asyncio.get_event_loop().time() - start_poll < 5.0:
                try:
                    if not await matched_btn.is_disabled():
                        break
                except Exception:
                    pass
                await self._interruptible_sleep(0.5, page=page, stop_check=stop_check, stop_event=stop_event)

            is_disabled = False
            try:
                is_disabled = await matched_btn.is_disabled()
            except Exception:
                pass

            logger.info(
                f"[TEAMS JOIN] Join button found (selector: '{matched_sel}', text='{btn_text}', "
                f"aria-label='{aria_label}', enabled={not is_disabled})"
            )

            if not is_disabled:
                logger.info(f"[TEAMS JOIN] Clicking Join button with selector: {matched_sel}")
                await matched_btn.click(timeout=4000)
                return True
            else:
                logger.warning("[TEAMS JOIN] Join button remained disabled after waiting.")
                return False

        return False

    async def _is_in_meeting(self, page: Page) -> bool:
        """Check if browser has entered the active in-meeting state."""
        for sel in TEAMS_SELECTORS["in_meeting_indicators"]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=500):
                    return True
            except Exception:
                continue
        return False

    async def _is_in_lobby(self, page: Page) -> bool:
        """Check if currently waiting in the lobby / admission waiting room."""
        for sel in TEAMS_SELECTORS["lobby_indicators"]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=500):
                    return True
            except Exception:
                continue
        return False

    async def _is_denied_or_ended(self, page: Page) -> bool:
        """Check if meeting was denied, ended, or access was removed."""
        for sel in TEAMS_SELECTORS["denied_or_ended_indicators"]:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=500):
                    return True
            except Exception:
                continue
        return False

    async def _wait_for_admission_or_meeting(
        self,
        page: Page,
        timeout_sec: int = 120,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> bool:
        """Polls until either admitted into the meeting, denied, timed out, or stopped."""
        logger.info(f"[TEAMS JOIN] Waiting for meeting entry or lobby admission (timeout={timeout_sec}s)...")
        start_time = asyncio.get_event_loop().time()
        poll_interval = 1.0

        while asyncio.get_event_loop().time() - start_time < timeout_sec:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

            # 1. Check if inside meeting
            if await self._is_in_meeting(page):
                logger.info("[TEAMS JOIN] Successfully confirmed entry into Microsoft Teams meeting!")
                return True

            # 2. Check if denied / ended
            if await self._is_denied_or_ended(page):
                logger.warning("[TEAMS JOIN] Entry denied or meeting ended by host.")
                raise TeamsAccessDeniedException("Teams host denied entry or meeting has ended.")

            # 3. Check lobby indicator
            if await self._is_in_lobby(page):
                logger.debug("[TEAMS JOIN] Still in waiting lobby. Waiting for host admission...")

            await self._interruptible_sleep(
                poll_interval,
                page=page,
                stop_check=stop_check,
                stop_event=stop_event,
            )

        # Timeout reached
        if await self._is_in_meeting(page):
            return True

        raise TeamsJoinException(f"Timed out after {timeout_sec}s waiting for Teams meeting admission.")

    async def join(
        self,
        page: Page,
        meet_url: str,
        display_name: Optional[str] = None,
        timeout_sec: int = 120,
        stop_check: Optional[Callable[[], bool]] = None,
        stop_event: Optional[asyncio.Event] = None,
        **kwargs,
    ) -> bool:
        """
        Execute the full Microsoft Teams Web Client guest join workflow:
        1. Navigate to Teams URL
        2. Handle Web Launcher ("Continue on this browser")
        3. Enter Display Name
        4. Turn OFF Microphone & Camera with verification
        5. Wait 2 seconds stability delay
        6. Click Join now
        7. Wait for lobby admission / in-meeting state
        8. Confirm in-meeting entry
        """
        target_name = display_name or self.display_name
        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)

        logger.info(f"[TEAMS JOIN] Navigating to Teams meeting: {meet_url}")
        try:
            if hasattr(page, "add_init_script"):
                init_res = page.add_init_script("""
                    (function() {
                        function isBlockedProtocol(url) {
                            if (!url || typeof url !== 'string') return false;
                            var s = url.trim().toLowerCase();
                            return s.indexOf('msteams:') === 0 || s.indexOf('ms-teams:') === 0 || s.indexOf('msteam:') === 0;
                        }
                        var origOpen = window.open;
                        window.open = function(url, target, features) {
                            if (isBlockedProtocol(url)) return null;
                            return origOpen.call(this, url, target, features);
                        };
                        try {
                            var origIframeSrc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, 'src');
                            if (origIframeSrc && origIframeSrc.set) {
                                Object.defineProperty(HTMLIFrameElement.prototype, 'src', {
                                    set: function(val) {
                                        if (isBlockedProtocol(val)) return;
                                        return origIframeSrc.set.call(this, val);
                                    },
                                    get: origIframeSrc.get,
                                    configurable: true,
                                    enumerable: true
                                });
                            }
                        } catch(e) {}
                    })();
                """)
                if asyncio.iscoroutine(init_res) or hasattr(init_res, "__await__"):
                    await init_res
        except Exception:
            pass

        try:
            await page.goto(meet_url, wait_until="domcontentloaded", timeout=timeout_sec * 1000)
        except PlaywrightTimeoutError:
            logger.warning("[TEAMS JOIN] Navigation timed out waiting for domcontentloaded; proceeding with page checks.")
        except Exception as e:
            self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
            raise TeamsJoinException(f"Failed navigating to Teams meeting: {e}")

        self._check_stop(page=page, stop_check=stop_check, stop_event=stop_event)
        await self._interruptible_sleep(0.5, page=page, stop_check=stop_check, stop_event=stop_event)

        # 1. Handle Web Launcher ("Continue on this browser")
        await self._handle_web_launcher(page, stop_check=stop_check, stop_event=stop_event)

        # 2. Wait for actual Pre-join screen to render
        prejoin_ready = await self._wait_for_prejoin_page(page, stop_check=stop_check, stop_event=stop_event)
        curr_url = getattr(page, "url", "") or ""
        if not prejoin_ready and self._is_launcher_url(curr_url):
            raise TeamsJoinException(f"Failed to transition from launcher to pre-join page (current URL: '{curr_url}')")

        # 3. Enter Display Name if requested
        await self._handle_display_name(page, target_name, stop_check=stop_check, stop_event=stop_event)

        # 4. Ensure Microphone and Camera are OFF + 2s stability wait
        await self._ensure_mic_cam_off(page, stop_check=stop_check, stop_event=stop_event)

        # 5. Click Join now
        joined_clicked = await self._click_join_button(page, stop_check=stop_check, stop_event=stop_event)
        if not joined_clicked:
            logger.warning("[TEAMS JOIN] Join button was not immediately clicked; checking if already connecting or in meeting...")

        # 6. Wait for admission or meeting entry
        return await self._wait_for_admission_or_meeting(
            page=page,
            timeout_sec=timeout_sec,
            stop_check=stop_check,
            stop_event=stop_event,
        )
