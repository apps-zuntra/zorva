"""Live Google Meet Audio Capture Verification Tool.

Launches Chrome, joins a Google Meet meeting, captures live participant audio
via Windows WASAPI loopback, and validates the captured audio on completion.
"""
import argparse
import asyncio
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.audio.capture import AudioCapture
from app.audio.processor import AudioProcessor
from app.meet.browser import MeetBrowser
from app.meet.joiner import MeetJoiner
from app.meet.monitor import MeetMonitor


async def run_live_test(meet_url: str, duration_limit: int = 300):
    print("=" * 65)
    print("  GOOGLE MEET LIVE AUDIO CAPTURE VERIFICATION")
    print("=" * 65)

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    out_dir = settings.meetings_dir / f"live_test_{timestamp}" / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_wav_path = out_dir / "meeting.wav"

    print(f"\n[1] Target Recording File: {raw_wav_path.resolve()}", flush=True)
    print(f"[2] Target Meet URL: {meet_url}", flush=True)

    # 1. Launch Chrome with persistent profile & audio enabled
    print("\n[3] Launching Chrome browser with authenticated profile...", flush=True)
    browser = MeetBrowser(headless=False)
    ctx = await browser.launch()
    page = await browser.get_or_create_page()

    # 2. Join Google Meet
    print(f"\n[4] Navigating to Google Meet and executing pre-join sequence...", flush=True)
    joiner = MeetJoiner(display_name=settings.bot_display_name)
    try:
        await joiner.join(page=page, meet_url=meet_url, timeout_sec=120)
        print("[*] Successfully completed join sequence!", flush=True)
    except Exception as e:
        print(f"\n[!] Notice during auto-join: {e}", flush=True)
        print("[*] You can complete the join manually in the opened Chrome window.", flush=True)

    # 3. Start WASAPI Audio Capture
    print(f"\n[5] Starting WASAPI loopback audio capture...", flush=True)
    capture = AudioCapture(output_path=raw_wav_path)
    capture.start()

    print("\n" + "#" * 65, flush=True)
    print("  RECORDING IS LIVE! Remote participant audio is now being captured.", flush=True)
    print("  Speak into the meeting or have another participant speak.", flush=True)
    print("  Press CTRL+C in this terminal (or close the call) when done.", flush=True)
    print("#" * 65 + "\n", flush=True)

    monitor = MeetMonitor(page=page)
    start_time = time.time()

    try:
        while True:
            elapsed = int(time.time() - start_time)
            if elapsed >= duration_limit:
                print(f"\n[*] Duration limit ({duration_limit}s) reached.")
                break

            stats = capture.get_stats()
            sys.stdout.write(
                f"\r  [RECORDING] {elapsed}s elapsed | "
                f"Frames: {stats['frames_written']:,} | "
                f"Bytes: {stats['bytes_written']:,} | "
                f"File: {stats['file_size_bytes']:,} B"
            )
            sys.stdout.flush()

            if page.is_closed():
                print("\n[*] Browser page closed by user.")
                break

            # Check if still in meeting
            try:
                still_in = await monitor.is_still_in_meeting()
                if not still_in:
                    print("\n[*] Meeting end detected.")
                    break
            except Exception:
                pass

            await asyncio.sleep(1)

    except KeyboardInterrupt:
        print("\n\n[*] Stop signal received from user.")
    finally:
        # 4. Stop capture and finalize WAV
        print("\n[6] Stopping audio capture and finalizing WAV file...")
        saved_path = capture.stop()

        print("[7] Closing browser...")
        try:
            await browser.close()
        except Exception:
            pass

    # 5. Validation and Whisper conversion
    print("\n" + "=" * 65)
    print("  AUDIO RECORDING VALIDATION REPORT")
    print("=" * 65)

    val_raw = AudioProcessor.validate_audio(saved_path)
    print("\nRaw Audio (WASAPI Loopback):")
    for k, v in val_raw.items():
        print(f"  • {k}: {v}")

    # Convert to 16kHz mono for Whisper
    whisper_path = AudioProcessor.convert_for_whisper(saved_path)
    val_whisper = AudioProcessor.validate_audio(whisper_path)
    print(f"\nWhisper Processed Audio (16kHz Mono) -> {whisper_path.name}:")
    for k, v in val_whisper.items():
        print(f"  • {k}: {v}")

    print("\n" + "=" * 65)
    if val_raw["is_valid"] and val_raw["duration_seconds"] > 1.0:
        print(f"  STATUS: SUCCESS")
        print(f"  Exact Recording Filename: {saved_path.resolve()}")
        print(f"  Whisper Recording Filename: {whisper_path.resolve()}")
        print(f"  Duration: {val_raw['duration_seconds']} seconds")
        print(f"  File Size: {val_raw['file_size_bytes']:,} bytes")
        print(f"  RMS Energy: {val_raw['rms_energy']}")
        if val_raw["rms_energy"] > 50:
            print("  Participant Voice Captured: YES (Audible audio energy detected)")
        else:
            print("  Participant Voice Captured: SILENT (Check participant mic volume)")
    else:
        print("  STATUS: FAILED / INSUFFICIENT DURATION")
    print("=" * 65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live Google Meet Audio Capture")
    parser.add_argument("--url", "-u", type=str, default="https://meet.google.com/new", help="Google Meet URL")
    parser.add_argument("--duration", "-d", type=int, default=300, help="Max duration in seconds")
    args = parser.parse_args()

    asyncio.run(run_live_test(meet_url=args.url, duration_limit=args.duration))
