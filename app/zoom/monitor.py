"""Zoom in-meeting monitor for lifecycle tracking and clean exit."""
import asyncio
from datetime import datetime
import logging
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from app.zoom.selectors import ZOOM_SELECTORS

logger = logging.getLogger(__name__)


def log_stop_trace(msg: str) -> None:
    """Format and log high-visibility timestamped STOP TRACE events."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    logger.info(f"[STOP TRACE] [{ts}] {msg}")


class ZoomMonitor:
    """Monitors an active Zoom Web Client meeting for termination, removal, or user stop."""

    def __init__(self, page: Page):
        self.page = page
        self._stop_requested = False
        self._stop_event = asyncio.Event()
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None

    def request_stop(self) -> None:
        """Signal monitor to stop and leave the Zoom meeting immediately."""
        self._stop_requested = True
        log_stop_trace("Stop signal sent to Zoom worker")
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None

        if current_loop is self._loop:
            try:
                self._stop_event.set()
            except Exception:
                pass
        elif self._loop and self._loop.is_running():
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except Exception:
                try:
                    self._stop_event.set()
                except Exception:
                    pass
        else:
            try:
                self._stop_event.set()
            except Exception:
                pass

    async def is_still_in_meeting(self) -> bool:
        """Check if bot is still active inside the Zoom meeting."""
        if self._stop_requested or self.page.is_closed():
            return False

        # 1. Check if any "Call ended" or "Removed" element is visible
        for sel in ZOOM_SELECTORS["call_ended_indicator"]:
            if self._stop_requested:
                return False
            try:
                if await self.page.locator(sel).first.is_visible(timeout=150):
                    logger.info(f"Detected Zoom end-of-meeting element: {sel}")
                    return False
            except Exception:
                pass

        # 2. Verify in-meeting controls or footer toolbar are present
        for indicator in ZOOM_SELECTORS["in_meeting_indicator"]:
            if self._stop_requested:
                return False
            try:
                if await self.page.locator(indicator).first.is_visible(timeout=250):
                    return True
            except Exception:
                continue

        # 3. Check for computer audio modal (still inside room)
        for audio_sel in ZOOM_SELECTORS["computer_audio_button"]:
            if self._stop_requested:
                return False
            try:
                if await self.page.locator(audio_sel).first.is_visible(timeout=150):
                    return True
            except Exception:
                continue

        return not self.page.is_closed()

    async def _dismiss_blocking_overlays(self) -> None:
        """Detect and dismiss any blocking Zoom overlay or modal (e.g. Join Audio dialog) using normal Playwright interaction."""
        log_stop_trace("Checking blocking overlays")
        if self.page.is_closed():
            return

        # 1. Check for Computer Audio dialogs
        for btn_sel in [
            'button:has-text("Join Audio by Computer")',
            'button:has-text("Computer Audio")',
            'button.join-audio-by-voip__join-btn',
            'button:has-text("Join with Computer Audio")',
        ]:
            try:
                btn = self.page.locator(btn_sel).first
                if await btn.is_visible(timeout=200):
                    logger.info(f"Dismissing audio modal by clicking: {btn_sel}")
                    await btn.click(force=True)
                    await self.page.wait_for_timeout(300)
                    break
            except Exception:
                pass

        # 2. Check for generic modal close / cancel buttons
        for close_sel in [
            'button[aria-label="Close"]',
            'button.zm-modal__close-btn',
            '.zm-modal button.close',
            'button:has-text("Cancel")',
            'button:has-text("Close")',
            'button:has-text("Got it")',
            'button:has-text("Stay in Meeting")',
        ]:
            try:
                c_btn = self.page.locator(close_sel).first
                if await c_btn.is_visible(timeout=150):
                    logger.info(f"Closing blocking overlay via: {close_sel}")
                    await c_btn.click(force=True)
                    await self.page.wait_for_timeout(200)
            except Exception:
                pass

    async def _activate_meeting_controls(self) -> bool:
        """Reveal Zoom controls using user-like mouse interaction within actual viewport boundaries."""
        if self.page.is_closed():
            return False

        try:
            # Query actual window dimensions and initial footer state
            raw_state = await self.page.evaluate("""
                () => {
                    const foot = document.getElementById('foot-bar') || document.querySelector('.footer.main-footer');
                    const leaveBtn = document.querySelector('#foot-bar .footer__leave-btn-container button') || document.querySelector('.footer__leave-btn-container button') || (foot ? foot.querySelector('button') : null);
                    const rect = foot ? foot.getBoundingClientRect() : null;
                    const style = foot ? window.getComputedStyle(foot) : null;
                    return {
                        innerWidth: window.innerWidth,
                        innerHeight: window.innerHeight,
                        footerClass: foot ? foot.className : '',
                        footerTransform: style ? style.transform : '',
                        footerRect: rect ? { top: rect.top, bottom: rect.bottom, height: rect.height } : null,
                    };
                }
            """)
            state_before = raw_state if isinstance(raw_state, dict) else {}

            win_w = state_before.get("innerWidth") or 1280
            win_h = state_before.get("innerHeight") or 720
            logger.info(
                f"[ZOOM CONTROLS] Before activation: viewport_height={win_h}, "
                f"footer_class='{state_before.get('footerClass')}', "
                f"transform='{state_before.get('footerTransform')}', "
                f"rect={state_before.get('footerRect')}"
            )

            # Sequence of user-like mouse movements inside the actual viewport
            # 1. Move to center of meeting content area
            await self.page.mouse.move(win_w / 2, win_h / 2)
            await self.page.wait_for_timeout(100)

            # 2. Move down towards lower content region
            await self.page.mouse.move(win_w / 2, max(0, win_h - 60))
            await self.page.wait_for_timeout(150)

            # 3. Move across lower bottom region where footer appears
            await self.page.mouse.move(max(0, win_w - 150), max(0, win_h - 25))
            await self.page.wait_for_timeout(300)

            # Check if controls are revealed
            for _ in range(4):
                raw_after = await self.page.evaluate("""
                    () => {
                        const foot = document.getElementById('foot-bar') || document.querySelector('.footer.main-footer');
                        const leaveBtn = document.querySelector('#foot-bar .footer__leave-btn-container button') || document.querySelector('.footer__leave-btn-container button') || (foot ? foot.querySelector('button') : null);
                        const fRect = foot ? foot.getBoundingClientRect() : null;
                        const fStyle = foot ? window.getComputedStyle(foot) : null;
                        const bRect = leaveBtn ? leaveBtn.getBoundingClientRect() : null;
                        
                        let topEl = null;
                        if (bRect) {
                            const cx = bRect.x + bRect.width / 2;
                            const cy = bRect.y + bRect.height / 2;
                            const elAtPt = document.elementFromPoint(cx, cy);
                            if (elAtPt) {
                                topEl = {
                                    tag: elAtPt.tagName.toLowerCase(),
                                    id: elAtPt.id || '',
                                    class: elAtPt.className || '',
                                    isLeaveOrDescendant: leaveBtn === elAtPt || leaveBtn.contains(elAtPt)
                                };
                            }
                        }

                        const winH = window.innerHeight;
                        const isFooterInView = fRect ? (fRect.bottom <= winH + 1 && fRect.top < winH) : true;
                        const isBtnInView = bRect ? (bRect.bottom <= winH + 1 && bRect.top >= 0) : true;
                        const transform = fStyle ? fStyle.transform : '';
                        const isTransformZero = !transform || transform === 'none' || transform.includes('matrix(1, 0, 0, 1, 0, 0)');

                        return {
                            footerClass: foot ? foot.className : '',
                            footerTransform: transform,
                            footerRect: fRect ? { top: fRect.top, bottom: fRect.bottom, height: fRect.height } : null,
                            leaveBtnRect: bRect ? { top: bRect.top, bottom: bRect.bottom, height: bRect.height, x: bRect.x, y: bRect.y } : null,
                            elementFromPoint: topEl,
                            isFooterInView: isFooterInView,
                            isBtnInView: isBtnInView,
                            isTransformZero: isTransformZero
                        };
                    }
                """)
                state_after = raw_after if isinstance(raw_after, dict) else {}
                logger.info(
                    f"[ZOOM CONTROLS] After activation: footer_class='{state_after.get('footerClass')}', "
                    f"transform='{state_after.get('footerTransform')}', footer_rect={state_after.get('footerRect')}, "
                    f"leave_btn_rect={state_after.get('leaveBtnRect')}, elementFromPoint={state_after.get('elementFromPoint')}"
                )

                if state_after.get("isFooterInView") or state_after.get("isBtnInView") or state_after.get("isTransformZero"):
                    return True

                await self.page.mouse.move(win_w / 2, max(0, win_h - 20))
                await self.page.wait_for_timeout(200)

        except Exception as e:
            logger.warning(f"Notice during controls activation: {e}")

        return False

    async def wait_until_left_meeting(self, timeout_sec: float = 6.0) -> bool:
        """Verify actual observable Zoom room departure using observable signals."""
        log_stop_trace("Waiting for departure confirmation")
        start_time = asyncio.get_event_loop().time()
        while (asyncio.get_event_loop().time() - start_time) < timeout_sec:
            if self.page.is_closed():
                return False

            try:
                curr_url = self.page.url
                # 1. URL navigated away to postattendee, leave, or out of meeting routes
                if "postattendee" in curr_url or "leave" in curr_url or ("/j/" not in curr_url and "/wc/" not in curr_url and "zoom.us" in curr_url):
                    log_stop_trace("Zoom departure CONFIRMED")
                    return True

                # 2. Call ended / Left indicator visible
                for sel in ZOOM_SELECTORS["call_ended_indicator"]:
                    try:
                        if await self.page.locator(sel).first.is_visible(timeout=100):
                            log_stop_trace("Zoom departure CONFIRMED")
                            return True
                    except Exception:
                        pass

                # 3. Check if all in-meeting indicators are gone
                has_in_meeting = False
                for ind in ZOOM_SELECTORS["in_meeting_indicator"]:
                    try:
                        if await self.page.locator(ind).first.is_visible(timeout=80):
                            has_in_meeting = True
                            break
                    except Exception:
                        pass

                if not has_in_meeting and ("postattendee" in curr_url or "zoom.us" in curr_url):
                    has_confirm = False
                    for c_sel in ZOOM_SELECTORS["leave_confirm_button"]:
                        try:
                            if await self.page.locator(c_sel).first.is_visible(timeout=80):
                                has_confirm = True
                                break
                        except Exception:
                            pass
                    if not has_confirm and ("/wc/" not in curr_url or "postattendee" in curr_url):
                        log_stop_trace("Zoom departure CONFIRMED")
                        return True

            except Exception as e:
                logger.debug(f"Departure check notice: {e}")

            await self.page.wait_for_timeout(200)

        return False

    async def _find_confirmation_button(self, timeout_sec: float = 2.0):
        """Poll for Zoom Leave Meeting confirmation button."""
        start_t = asyncio.get_event_loop().time()
        while (asyncio.get_event_loop().time() - start_t) < timeout_sec:
            if self.page.is_closed():
                return None
            for c_sel in ZOOM_SELECTORS["leave_confirm_button"]:
                try:
                    c_loc = self.page.locator(c_sel).first
                    if await c_loc.is_visible(timeout=100):
                        return c_loc
                except Exception:
                    continue
            await self.page.wait_for_timeout(150)
        return None

    async def leave_meeting(self) -> bool:
        """Cleanly leave the Zoom meeting by executing the real Zoom Leave UI flow.
        
        Returns:
            bool: True if Zoom departure was confirmed, False if leave failed.
        """
        log_stop_trace("leave_meeting START")
        if self.page.is_closed():
            log_stop_trace("LEAVE FAILED: Page is already closed before leave started")
            return False

        # Check if already ended
        for sel in ZOOM_SELECTORS["call_ended_indicator"]:
            try:
                if await self.page.locator(sel).first.is_visible(timeout=100):
                    log_stop_trace("Zoom departure CONFIRMED (meeting already ended on screen)")
                    return True
            except Exception:
                pass

        # 1. Dismiss blocking modals
        await self._dismiss_blocking_overlays()

        # 2. Activate meeting controls via user-like mouse movement
        await self._activate_meeting_controls()

        # 3. Locate Leave button matching scoped footer selectors
        leave_btn = None
        used_selector = None
        for sel in ZOOM_SELECTORS["leave_button"]:
            try:
                loc = self.page.locator(sel).first
                if await loc.is_visible(timeout=300):
                    leave_btn = loc
                    used_selector = sel
                    break
            except Exception:
                continue

        if not leave_btn:
            for text_sel in [
                '#foot-bar button:has-text("Leave")',
                '#foot-bar button:has-text("End")',
                '#foot-bar button[aria-label*="Leave" i]',
                '#foot-bar button[aria-label*="End" i]',
                'footer button:has-text("Leave")',
                'footer button:has-text("End")',
            ]:
                try:
                    loc = self.page.locator(text_sel).first
                    if await loc.is_visible(timeout=200):
                        leave_btn = loc
                        used_selector = text_sel
                        break
                except Exception:
                    continue

        if not leave_btn:
            log_stop_trace("LEAVE FAILED: Leave button not found in DOM")
            logger.warning("[ZOOM LEAVE DEBUG] No Leave button element found matching footer selectors")
            return False

        # 4. Verify physical viewport position and elementFromPoint hit-testing
        is_in_viewport = True
        try:
            raw_geo = await leave_btn.evaluate("""
                (el) => {
                    const r = el.getBoundingClientRect();
                    const winH = window.innerHeight;
                    const winW = window.innerWidth;
                    const cx = r.x + r.width / 2;
                    const cy = r.y + r.height / 2;
                    const topEl = document.elementFromPoint(cx, cy);
                    const inside = (r.bottom <= winH + 1) && (r.top >= 0) && (r.right <= winW + 1) && (r.left >= 0);
                    const hitMatch = topEl ? (topEl === el || el.contains(topEl)) : false;
                    const text = (el.innerText || el.textContent || '').trim();
                    const aria = el.getAttribute('aria-label') || '';
                    const disabled = el.disabled || el.getAttribute('aria-disabled') === 'true';
                    return {
                        inside: inside,
                        hitMatch: hitMatch,
                        topElTag: topEl ? topEl.tagName.toLowerCase() : 'null',
                        text: text,
                        aria: aria,
                        disabled: disabled,
                        rect: { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height }
                    };
                }
            """)
            geo_info = raw_geo if isinstance(raw_geo, dict) else {}

            # Ignore security/encryption badge if matched
            b_text = geo_info.get("text", "")
            b_aria = geo_info.get("aria", "")
            if "encrypt" in b_text.lower() or "encrypt" in b_aria.lower() or "shield" in b_aria.lower() or "security" in b_aria.lower():
                logger.warning(f"Ignoring security/encryption control: text='{b_text}', aria='{b_aria}'")
                log_stop_trace("LEAVE FAILED: Scoped selector matched security/encryption badge")
                return False

            if geo_info.get("disabled"):
                logger.warning("Leave button is marked disabled")
                log_stop_trace("LEAVE FAILED: Leave button is disabled")
                return False

            if "inside" in geo_info:
                is_in_viewport = bool(geo_info.get("inside"))
        except Exception as e:
            logger.debug(f"Notice during leave button viewport check: {e}")

        logger.info("[ZOOM LEAVE] Leave button located")
        logger.info(f"[ZOOM LEAVE] Leave button inside viewport = {is_in_viewport}")

        if not is_in_viewport:
            log_stop_trace("LEAVE FAILED: Leave button is outside viewport and could not be revealed")
            return False

        log_stop_trace("Leave button FOUND")

        # 5. Keyboard activation of Leave button
        logger.info("[ZOOM LEAVE] Focusing Leave button")
        is_active = False
        try:
            f_res = leave_btn.focus()
            if asyncio.iscoroutine(f_res) or hasattr(f_res, "__await__"):
                await f_res
            raw_active = await leave_btn.evaluate("el => document.activeElement === el || el.contains(document.activeElement)")
            is_active = bool(raw_active)
        except Exception as e:
            logger.debug(f"Notice focusing Leave button: {e}")

        logger.info(f"[ZOOM LEAVE] Active element is Leave button = {is_active}")
        logger.info("[ZOOM LEAVE] Activating Leave with keyboard Enter")
        try:
            if hasattr(self.page, "keyboard") and hasattr(self.page.keyboard, "press"):
                kp_res = self.page.keyboard.press("Enter")
                if asyncio.iscoroutine(kp_res) or hasattr(kp_res, "__await__"):
                    await kp_res
            log_stop_trace("Leave button ACTIVATED (Keyboard Enter)")
        except Exception as e:
            logger.warning(f"Notice pressing Enter on Leave button: {e}")

        # Check for confirmation popover from keyboard activation
        confirm_btn = await self._find_confirmation_button(timeout_sec=2.0)

        # 6. Fallback to single pointer click if keyboard activation didn't produce confirmation
        if confirm_btn:
            logger.info("[ZOOM LEAVE] Leave confirmation detected")
        else:
            logger.info("[ZOOM LEAVE] Keyboard activation did not produce confirmation")
            logger.info("[ZOOM LEAVE] Falling back to one pointer click")
            try:
                box = await leave_btn.bounding_box()
                if box:
                    await self.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                else:
                    await leave_btn.click(timeout=2000)
                log_stop_trace("Leave button CLICKED (Pointer click fallback)")
            except Exception as e:
                logger.warning(f"Error clicking Leave button: {e}")

            confirm_btn = await self._find_confirmation_button(timeout_sec=2.5)
            if confirm_btn:
                logger.info("[ZOOM LEAVE] Leave confirmation detected")
            else:
                log_stop_trace("LEAVE FAILED: Neither keyboard Enter nor pointer click opened Leave confirmation")
                return False

        # 7. Activate Leave Meeting confirmation button
        log_stop_trace("Leave confirmation FOUND")
        logger.info("[ZOOM LEAVE] Focusing Leave Meeting confirmation")
        try:
            cf_res = confirm_btn.focus()
            if asyncio.iscoroutine(cf_res) or hasattr(cf_res, "__await__"):
                await cf_res
            logger.info("[ZOOM LEAVE] Activating Leave Meeting with keyboard Enter")
            if hasattr(self.page, "keyboard") and hasattr(self.page.keyboard, "press"):
                ckp_res = self.page.keyboard.press("Enter")
                if asyncio.iscoroutine(ckp_res) or hasattr(ckp_res, "__await__"):
                    await ckp_res
            log_stop_trace("Leave confirmation ACTIVATED (Keyboard Enter)")
        except Exception as e:
            logger.warning(f"Error focusing/pressing Enter on confirmation: {e}")
            try:
                await confirm_btn.click(timeout=2000)
                log_stop_trace("Leave confirmation CLICKED")
            except Exception:
                pass

        logger.info("[ZOOM LEAVE] Waiting for actual departure")
        if await self.wait_until_left_meeting(timeout_sec=2.5):
            logger.info("[ZOOM LEAVE] Departure confirmed")
            return True

        # Pointer click fallback on confirmation button if keyboard Enter was not processed
        try:
            if not self.page.is_closed() and await confirm_btn.is_visible(timeout=200):
                logger.info("[ZOOM LEAVE] Retrying confirmation via pointer click")
                await confirm_btn.click(timeout=2000)
                log_stop_trace("Leave confirmation CLICKED")
        except Exception:
            pass

        if await self.wait_until_left_meeting(timeout_sec=3.5):
            logger.info("[ZOOM LEAVE] Departure confirmed")
            return True

        log_stop_trace("LEAVE FAILED: Normal Zoom Leave UI sequence could not confirm departure")
        return False

    async def leave_call(self) -> bool:
        """Alias for leave_meeting."""
        return await self.leave_meeting()

    async def ensure_muted(self) -> None:
        """Quick in-meeting check to ensure mic is muted."""
        if self._stop_requested or self.page.is_closed():
            return
        try:
            js_mute = """
            () => {
                const buttons = Array.from(document.querySelectorAll('button, a, [role="button"]'));
                for (const b of buttons) {
                    const txt = (b.innerText || b.textContent || '').trim().toLowerCase();
                    const aria = (b.getAttribute('aria-label') || '').toLowerCase();
                    if ((txt === 'mute' || aria === 'mute' || aria.includes('mute my microphone')) && !txt.includes('unmute') && !aria.includes('unmute')) {
                        b.click();
                        return true;
                    }
                }
                return false;
            }
            """
            await self.page.evaluate(js_mute)
        except Exception:
            pass

    async def monitor_until_end(self, poll_interval: float = 2.0) -> bool:
        """Poll Zoom meeting status until call ends or user requests stop.
        
        Returns:
            bool: True if meeting ended / left successfully, False if leave failed.
        """
        logger.info("Zoom meeting monitor started. Monitoring call status...")

        while not self._stop_requested:
            try:
                still_in = await self.is_still_in_meeting()
                if not still_in:
                    logger.info("Zoom meeting has concluded or stop was signaled.")
                    log_stop_trace("Zoom departure CONFIRMED (meeting ended by host)")
                    return True
                await self.ensure_muted()
            except Exception as e:
                logger.warning(f"Error checking Zoom meeting status: {e}")
                if self.page.is_closed():
                    break

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_interval)
            except asyncio.TimeoutError:
                pass

        if self._stop_requested:
            logger.info("Stop requested by user. Leaving Zoom meeting cleanly...")
            return await self.leave_meeting()

        return True

