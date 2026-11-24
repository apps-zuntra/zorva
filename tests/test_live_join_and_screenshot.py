import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import async_playwright
from app.config import settings

async def run_join_and_screenshot():
    url = "https://meet.google.com/axs-aoeu-xam"
    print(f"[*] Navigating to {url} with persistent profile...", flush=True)

    pw = await async_playwright().start()
    ctx = await pw.chromium.launch_persistent_context(
        user_data_dir=str(settings.browser_profile_dir),
        channel="chrome",
        headless=False,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ],
        ignore_default_args=["--mute-audio"],
    )
    page = await ctx.new_page()
    await page.goto(url, wait_until="domcontentloaded")
    await asyncio.sleep(4)

    # Screenshot 1: Initial load
    await page.screenshot(path="data/step1_initial_load.png")
    print("[1] Screenshot 1 saved to data/step1_initial_load.png", flush=True)

    # 1. Dismiss any 'Got it' or 'Dismiss' popups
    for sel in ['button:has-text("Got it")', 'button:has-text("Dismiss")', '[aria-label*="Got it" i]']:
        try:
            elem = page.locator(sel).first
            if await elem.is_visible(timeout=1000):
                print(f"[*] Dismissing popup: {sel}", flush=True)
                await elem.click()
                await asyncio.sleep(0.5)
        except Exception:
            pass

    # 2. Mute microphone and camera
    for mic_sel in ['button[aria-label*="Turn off microphone" i]', 'button[aria-label*="turn off microphone" i]']:
        try:
            b = page.locator(mic_sel).first
            if await b.is_visible(timeout=1000):
                await b.click()
                print(f"[*] Muted mic via {mic_sel}", flush=True)
                break
        except Exception:
            pass

    for cam_sel in ['button[aria-label*="Turn off camera" i]', 'button[aria-label*="turn off camera" i]']:
        try:
            b = page.locator(cam_sel).first
            if await b.is_visible(timeout=1000):
                await b.click()
                print(f"[*] Muted camera via {cam_sel}", flush=True)
                break
        except Exception:
            pass

    # 3. Fill in bot name
    name_loc = page.locator('input[aria-label*="Your name" i], input[placeholder*="Your name" i], input[type="text"]').first
    if await name_loc.is_visible(timeout=2000):
        print("[*] Found name input field. Typing 'AI Meeting Bot'...", flush=True)
        await name_loc.click()
        await name_loc.fill("")
        await name_loc.press_sequentially("AI Meeting Bot", delay=50)
        await page.keyboard.press("Tab")
        await asyncio.sleep(1)

    await page.screenshot(path="data/step2_name_entered.png")
    print("[2] Screenshot 2 saved to data/step2_name_entered.png", flush=True)

    # 4. Click 'Ask to join' or 'Join now'
    join_button_locators = [
        'button:has-text("Ask to join")',
        'button:has-text("Join now")',
        'button:has-text("Join")',
        '//span[contains(text(), "Ask to join")]/ancestor::button',
        '//span[contains(text(), "Join now")]/ancestor::button',
        '[aria-label*="Ask to join" i]',
        '[aria-label*="Join now" i]',
    ]

    clicked = False
    for j_sel in join_button_locators:
        try:
            btn = page.locator(j_sel).first
            if await btn.is_visible(timeout=2000):
                print(f"[*] Found join button with selector: {j_sel}", flush=True)
                await btn.click()
                print("[*] Clicked Join button!", flush=True)
                clicked = True
                break
        except Exception as e:
            print(f"[!] Error clicking {j_sel}: {e}", flush=True)

    if not clicked:
        print("[!] Could not click join button automatically. Trying Enter key...", flush=True)
        await page.keyboard.press("Enter")

    await asyncio.sleep(3)
    await page.screenshot(path="data/step3_after_join_click.png")
    print("[3] Screenshot 3 saved to data/step3_after_join_click.png", flush=True)

    print("\n[*] Waiting 20 seconds on page to allow host to admit...", flush=True)
    await asyncio.sleep(20)

    await page.screenshot(path="data/step4_in_meeting_or_lobby.png")
    print("[4] Screenshot 4 saved to data/step4_in_meeting_or_lobby.png", flush=True)

    await ctx.close()
    await pw.stop()

if __name__ == "__main__":
    asyncio.run(run_join_and_screenshot())
