"""Persistent Chrome browser launcher and context manager for Google Meet."""
import asyncio
import logging
from pathlib import Path
import shutil
import sys
from typing import Optional
from playwright.async_api import async_playwright, BrowserContext, Page

from app.config import settings

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

logger = logging.getLogger(__name__)


def get_profile_dir(account_id: Optional[str] = None) -> Path:
    """Returns the persistent browser profile directory for a specific meeting account."""
    if account_id and account_id != "default_account":
        p = settings.resolved_data_dir / "browser_profiles" / account_id
    else:
        p = settings.browser_profile_dir
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()


def is_profile_authenticated(account_id: Optional[str] = None) -> dict:
    """Check if the specified browser profile has an active signed-in Google account."""
    profile_dir = get_profile_dir(account_id)
    pref_file = profile_dir / "Default" / "Preferences"

    if pref_file.exists():
        try:
            import json
            data = json.loads(pref_file.read_text(encoding="utf-8"))
            account_info = data.get("account_info", [])
            if account_info and len(account_info) > 0:
                first_acc = account_info[0]
                return {
                    "is_signed_in": True,
                    "email": first_acc.get("email"),
                    "full_name": first_acc.get("full_name") or first_acc.get("given_name"),
                    "account_id": first_acc.get("account_id"),
                }
        except Exception as e:
            logger.debug(f"Error inspecting profile preferences: {e}")

    return {
        "is_signed_in": False,
        "email": None,
        "full_name": None,
        "message": "No signed-in Google account found. Sign in via 'Google Login' to avoid being blocked by Google Meet.",
    }


def _configure_protocol_handler_prefs(profile_dir: Path) -> None:
    """Configures Chrome user profile preferences to suppress external protocol popups for Teams."""
    try:
        pref_dir = profile_dir / "Default"
        pref_dir.mkdir(parents=True, exist_ok=True)
        pref_file = pref_dir / "Preferences"

        prefs = {}
        if pref_file.exists():
            try:
                import json
                prefs = json.loads(pref_file.read_text(encoding="utf-8"))
            except Exception:
                prefs = {}

        protocol_handler = prefs.setdefault("protocol_handler", {})
        allowed_origin_protocol_pairs = protocol_handler.setdefault("allowed_origin_protocol_pairs", {})

        teams_origins = [
            "https://teams.microsoft.com:443",
            "https://teams.microsoft.com",
            "https://teams.live.com:443",
            "https://teams.live.com",
        ]
        for origin in teams_origins:
            pairs = allowed_origin_protocol_pairs.setdefault(origin, {})
            pairs["msteams"] = False
            pairs["ms-teams"] = False

        excluded_schemes = protocol_handler.setdefault("excluded_schemes", {})
        excluded_schemes["msteams"] = True
        excluded_schemes["ms-teams"] = True

        import json
        pref_file.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    except Exception as e:
        logger.debug(f"Error configuring protocol handler preferences: {e}")


class MeetBrowser:
    """Manages the persistent Chrome browser context using Playwright."""

    def __init__(
        self,
        user_data_dir: Optional[Path] = None,
        account_id: Optional[str] = None,
        headless: Optional[bool] = None,
    ):
        if user_data_dir is not None:
            self.user_data_dir = Path(user_data_dir).resolve()
        else:
            self.user_data_dir = get_profile_dir(account_id)
        self.headless = headless if headless is not None else settings.headless
        self._playwright = None
        self._context: Optional[BrowserContext] = None

    async def launch(self) -> BrowserContext:
        """Launch Chrome with persistent user profile and required media permissions."""
        if self._context:
            return self._context

        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        _configure_protocol_handler_prefs(self.user_data_dir)
        logger.info(f"Launching Chrome with profile: {self.user_data_dir} (headless={self.headless})")

        self._playwright = await async_playwright().start()

        # Browser flags to allow smooth automation, avoid permission prompts, and enable loopback
        args = [
            "--start-maximized",
            "--disable-blink-features=AutomationControlled",
            "--use-fake-ui-for-media-stream",  # Auto-grants mic/cam permissions without prompt
            "--disable-infobars",
            "--no-first-run",
            "--no-default-browser-check",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-features=ExternalProtocolDialog",
            "--disable-external-intent-requests",
        ]

        # Use system Chrome if available, fallback to chromium
        channel = "chrome"

        launch_kwargs = {
            "user_data_dir": str(self.user_data_dir),
            "headless": self.headless,
            "args": args,
            "permissions": ["microphone", "camera"],
            "no_viewport": True,
            "ignore_default_args": ["--mute-audio", "--enable-automation"],
        }

        try:
            self._context = await self._playwright.chromium.launch_persistent_context(
                channel=channel,
                **launch_kwargs,
            )
        except Exception as e:
            logger.warning(f"Failed to launch with channel='{channel}': {e}. Falling back to default chromium.")
            self._context = await self._playwright.chromium.launch_persistent_context(
                **launch_kwargs,
            )

        # Anti-detection stealth patch and external protocol blocker
        try:
            await self._context.add_init_script("""
                // Anti-detection patch
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });

                // Suppress external custom protocol handler invocations (ms-teams:, msteams:)
                (function() {
                    function isBlockedProtocol(url) {
                        if (!url || typeof url !== 'string') return false;
                        var s = url.trim().toLowerCase();
                        return s.indexOf('msteams:') === 0 || s.indexOf('ms-teams:') === 0 || s.indexOf('msteam:') === 0;
                    }

                    var origOpen = window.open;
                    window.open = function(url, target, features) {
                        if (isBlockedProtocol(url)) {
                            return null;
                        }
                        return origOpen.call(this, url, target, features);
                    };

                    try {
                        var origIframeSrc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, 'src');
                        if (origIframeSrc && origIframeSrc.set) {
                            Object.defineProperty(HTMLIFrameElement.prototype, 'src', {
                                set: function(val) {
                                    if (isBlockedProtocol(val)) {
                                        return;
                                    }
                                    return origIframeSrc.set.call(this, val);
                                },
                                get: origIframeSrc.get,
                                configurable: true,
                                enumerable: true
                            });
                        }
                    } catch(e) {}

                    try {
                        var origSetAttr = Element.prototype.setAttribute;
                        Element.prototype.setAttribute = function(name, val) {
                            if ((name === 'src' || name === 'href') && isBlockedProtocol(val)) {
                                return;
                            }
                            return origSetAttr.call(this, name, val);
                        };
                    } catch(e) {}

                    try {
                        var origAnchorClick = HTMLAnchorElement.prototype.click;
                        HTMLAnchorElement.prototype.click = function() {
                            if (isBlockedProtocol(this.href)) {
                                return;
                            }
                            return origAnchorClick.apply(this, arguments);
                        };
                    } catch(e) {}
                })();
            """)
        except Exception:
            pass

        return self._context

    async def get_or_create_page(self) -> Page:
        """Get the first existing page or create a new one."""
        ctx = await self.launch()
        if ctx.pages:
            return ctx.pages[0]
        return await ctx.new_page()

    async def close(self) -> None:
        """Cleanly close the browser context and stop Playwright."""
        if self._context:
            try:
                logger.info("Closing Chrome browser context...")
                await self._context.close()
            except Exception as e:
                logger.warning(f"Error closing browser context: {e}")
            finally:
                self._context = None

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception as e:
                logger.warning(f"Error stopping Playwright: {e}")
            finally:
                self._playwright = None


async def run_auth_helper():
    """CLI utility for the user to authenticate into Google manually."""
    print("=" * 60)
    print("GOOGLE AUTHENTICATION HELPER")
    print("=" * 60)
    print(f"Launching Chrome with persistent profile: {settings.browser_profile_dir}")
    print("Please log in to your Google Account in the opened Chrome window.")
    print("Once logged in, close the browser window to save your session.\n")

    browser = MeetBrowser(headless=False)
    ctx = await browser.launch()
    page = await browser.get_or_create_page()
    await page.goto("https://accounts.google.com")

    print("Browser opened. Waiting for you to finish logging in...")
    try:
        # Wait until the user closes the page or browser
        while ctx.pages:
            await asyncio.sleep(1)
    except Exception:
        pass
    finally:
        await browser.close()
        print("\nSession saved locally! You can now run the bot.")


if __name__ == "__main__":
    asyncio.run(run_auth_helper())
