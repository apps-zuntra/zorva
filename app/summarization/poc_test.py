"""Ollama Meeting Summarization and Notes Generation PoC CLI Tool.

Run this script to test local LLM summarization and structured notes generation
from any transcript file or the latest meeting transcript.
"""
import argparse
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config import settings
from app.summarization.ollama_service import OllamaService


def run_summarization_poc(
    transcript_path: Path,
    model_name: str = None,
    base_url: str = None,
    mock: bool = False,
):
    print("=" * 65)
    print("  AI Meeting Bot — Phase 5 Local LLM Summarization (Ollama) PoC")
    print("=" * 65)

    service = OllamaService(
        base_url=base_url,
        model=model_name,
        force_mock=mock,
    )

    print(f"[*] Ollama Base URL: {service.base_url}")
    print(f"[*] Target LLM Model: '{service.model}'")
    print(f"[*] Force Mock Mode: {mock}")

    is_healthy = service.check_health()
    print(f"[*] Ollama Daemon Reachable: {is_healthy}")
    if is_healthy:
        models = service.list_models()
        print(f"[*] Locally Available Models: {models if models else 'None pulled yet'}")
    else:
        print("[!] Note: Local Ollama daemon is currently offline. Template-based fallback will be used.")

    if not transcript_path.exists():
        print(f"\n[!] Error: Transcript file not found: {transcript_path}")
        return

    transcript_content = transcript_path.read_text(encoding="utf-8")
    print(f"\n[*] Loaded Transcript ({len(transcript_content)} chars):")
    print("-" * 50)
    print(transcript_content[:300] + ("..." if len(transcript_content) > 300 else ""))
    print("-" * 50)

    # 1. Generate Notes
    print("\n[*] Generating Structured Meeting Notes...")
    start_t = time.time()
    notes = service.generate_notes(transcript_content)
    notes_time = time.time() - start_t
    print(f"[+] Notes generated in {notes_time:.2f}s")

    # 2. Generate Summary
    print("\n[*] Generating Executive Summary...")
    start_t = time.time()
    summary = service.generate_summary(transcript_content)
    summary_time = time.time() - start_t
    print(f"[+] Summary generated in {summary_time:.2f}s")

    # 3. Save files
    meeting_dir = transcript_path.parent.parent if transcript_path.parent.name == "transcript" else transcript_path.parent
    notes_dir = meeting_dir / "notes"
    summary_dir = meeting_dir / "summary"
    notes_file, summary_file = service.save_notes_and_summary(notes, summary, notes_dir, summary_dir)

    print("\n" + "=" * 65)
    print("  GENERATED ARTIFACTS")
    print("=" * 65)
    print(f"  • Notes File:   {notes_file.resolve()}")
    print(f"  • Summary File: {summary_file.resolve()}")

    print("\n--- Meeting Notes ---")
    print(notes)

    print("\n--- Executive Summary ---")
    print(summary)
    print("=" * 65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ollama Meeting Summarization PoC")
    parser.add_argument(
        "--transcript", "-t",
        type=str,
        default="data/meetings/live_test_20260921_150702/transcript/transcript.txt",
        help="Path to transcript.txt file",
    )
    parser.add_argument("--model", "-m", type=str, default=None, help="Ollama model name (e.g. llama3.2:3b)")
    parser.add_argument("--url", "-u", type=str, default=None, help="Ollama base URL")
    parser.add_argument("--mock", action="store_true", help="Force mock generation")
    args = parser.parse_args()

    run_summarization_poc(
        transcript_path=Path(args.transcript),
        model_name=args.model,
        base_url=args.url,
        mock=args.mock,
    )
