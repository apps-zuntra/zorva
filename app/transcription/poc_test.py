"""Faster-Whisper Speech-to-Text Proof-of-Concept CLI Tool.

Run this script to test local Whisper transcription on any audio file or
the latest recorded meeting audio.
"""
import argparse
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config import settings
from app.transcription.whisper_service import WhisperService, FASTER_WHISPER_AVAILABLE


def run_transcription_poc(
    audio_path: Path,
    model_name: str = "base",
    device: str = "auto",
    compute_type: str = "default",
    language: str = None,
    mock: bool = False,
):
    print("=" * 65)
    print("  AI Meeting Bot — Phase 4 Local Speech-to-Text (Whisper) PoC")
    print("=" * 65)

    print(f"[*] Input audio file: {audio_path.resolve()}")
    print(f"[*] Model: '{model_name}' | Device: '{device}' | Compute: '{compute_type}'")
    print(f"[*] Faster-whisper available: {FASTER_WHISPER_AVAILABLE}")
    print(f"[*] Force mock mode: {mock}")

    if not audio_path.exists():
        print(f"\n[!] Error: Audio file does not exist: {audio_path}")
        return

    service = WhisperService(
        model_name=model_name,
        device=device,
        compute_type=compute_type,
        force_mock=mock,
    )

    print("\n[*] Starting transcription inference...")
    start_t = time.time()
    try:
        result = service.transcribe(audio_path, language=language)
        elapsed = time.time() - start_t
    except Exception as e:
        print(f"\n[!] Transcription failed: {e}")
        return

    out_dir = audio_path.parent.parent / "transcript" if audio_path.parent.name == "audio" else audio_path.parent
    txt_path, json_path = service.save_transcript_files(result, out_dir)

    print("\n" + "=" * 65)
    print("  TRANSCRIPTION RESULTS")
    print("=" * 65)
    print(f"  • Detected Language: {result.get('language')} (confidence: {result.get('language_probability', 0):.2f})")
    print(f"  • Audio Duration: {result.get('duration', 0):.2f}s")
    print(f"  • Inference Time: {elapsed:.2f}s ({result.get('duration', 0) / max(0.001, elapsed):.1f}x real-time speed)")
    print(f"  • Total Segments: {len(result.get('segments', []))}")
    print(f"  • Saved TXT: {txt_path.resolve()}")
    print(f"  • Saved JSON: {json_path.resolve()}")

    print("\n--- Formatted Transcript ---")
    print(result.get("text", "(Empty transcript)"))
    print("=" * 65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local Whisper STT PoC")
    parser.add_argument("--audio", "-a", type=str, default="data/meetings/live_test_20260921_150702/audio/meeting.wav", help="Input audio file path")
    parser.add_argument("--model", "-m", type=str, default="base", help="Whisper model name (tiny, base, small, medium, large-v3)")
    parser.add_argument("--device", "-d", type=str, default="auto", help="Compute device (auto, cpu, cuda)")
    parser.add_argument("--language", "-l", type=str, default=None, help="Spoken language code (e.g. en)")
    parser.add_argument("--mock", action="store_true", help="Force mock transcription")
    args = parser.parse_args()

    run_transcription_poc(
        audio_path=Path(args.audio),
        model_name=args.model,
        device=args.device,
        language=args.language,
        mock=args.mock,
    )
