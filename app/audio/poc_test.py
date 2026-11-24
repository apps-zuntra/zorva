"""Audio Capture Proof-of-Concept CLI Tool.

Run this script to test Windows WASAPI loopback capture and verify audio format conversion.
"""
import argparse
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.audio.capture import AudioCapture, PYAUDIO_AVAILABLE
from app.audio.processor import AudioProcessor


def print_audio_devices():
    print("\n--- Audio Devices ---")
    if not PYAUDIO_AVAILABLE:
        print("[!] PyAudioWPatch is not available. Mock mode will be used.")
        return

    try:
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()
        wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        print(f"WASAPI Host API Index: {wasapi_info['index']}, Devices: {wasapi_info['deviceCount']}")

        try:
            loopback = p.get_default_wasapi_loopback()
            print(f"[+] Default WASAPI Loopback Device: [{loopback['index']}] {loopback['name']}")
        except Exception as e:
            print(f"[!] Default loopback device lookup: {e}")

        print("\nAll Available Loopback Devices:")
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if dev.get("isLoopbackDevice"):
                print(f"  * [{dev['index']}] {dev['name']} ({dev['maxInputChannels']} ch, {int(dev['defaultSampleRate'])} Hz)")
        p.terminate()
    except Exception as e:
        print(f"[!] Error querying audio devices: {e}")
    print("---------------------\n")


def run_poc(duration: int, output_path: Path, device_index: int = None, force_mock: bool = False):
    print("=" * 60)
    print("  AI Meeting Bot - Phase 3 Audio Capture Proof of Concept")
    print("=" * 60)

    print_audio_devices()

    print(f"[*] Target output file: {output_path.resolve()}")
    print(f"[*] Recording duration: {duration} seconds")
    print(f"[*] Force mock: {force_mock}")

    capture = AudioCapture(
        output_path=output_path,
        device_index=device_index,
        force_mock=force_mock,
    )

    print("\n[*] Starting audio capture...")
    capture.start()

    try:
        for elapsed in range(1, duration + 1):
            time.sleep(1)
            stats = capture.get_stats()
            sys.stdout.write(f"\r  [Recording] {elapsed}/{duration}s | Frames: {stats['frames_written']} | Bytes: {stats['bytes_written']}")
            sys.stdout.flush()
    except KeyboardInterrupt:
        print("\n[!] Recording interrupted by user.")

    print("\n[*] Stopping capture and finalizing WAV file...")
    saved_path = capture.stop()
    print(f"[+] Saved raw capture to: {saved_path}")

    # 1. Validate captured audio
    print("\n--- Audio Validation ---")
    val = AudioProcessor.validate_audio(saved_path)
    for k, v in val.items():
        print(f"  {k}: {v}")

    # 2. Convert for Whisper
    print("\n--- Whisper Conversion (16kHz Mono) ---")
    whisper_path = AudioProcessor.convert_for_whisper(saved_path)
    val_whisper = AudioProcessor.validate_audio(whisper_path)
    for k, v in val_whisper.items():
        print(f"  {k}: {v}")

    print("\n" + "=" * 60)
    if val["is_valid"] and val_whisper["is_valid"]:
        print("  [SUCCESS] Audio capture and Whisper processing verified!")
    else:
        print("  [WARNING] Audio file generated but validation reported issues.")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WASAPI Loopback Audio Capture PoC")
    parser.add_argument("--duration", "-d", type=int, default=5, help="Capture duration in seconds (default: 5)")
    parser.add_argument("--output", "-o", type=str, default="data/poc_test.wav", help="Output WAV path")
    parser.add_argument("--device", type=int, default=None, help="Device index override")
    parser.add_argument("--mock", action="store_true", help="Force mock capture mode")
    args = parser.parse_args()

    run_poc(
        duration=args.duration,
        output_path=Path(args.output),
        device_index=args.device,
        force_mock=args.mock,
    )
