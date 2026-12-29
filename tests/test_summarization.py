"""Tests for Phase 5 Local LLM Summarization and Notes Generation (Ollama) with semantic salience and natural rendering."""
import json
import sys
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.config import settings
from app.database import db, BotState
from app.summarization.ollama_service import (
    OllamaService,
    OllamaServiceException,
    SILENT_MEETING_MESSAGE,
)
from app.summarization.evidence import (
    MeetingEvidence,
    ActionItemEvidence,
    DecisionEvidence,
    DiscussionPointEvidence,
    EMPTY_FALLBACK_TEXT,
    EMPTY_DECISIONS_TEXT,
    EMPTY_ACTIONS_TEXT,
    EMPTY_NEXT_STEPS_TEXT,
    EMPTY_QUESTIONS_TEXT,
    extract_evidence_deterministic,
    validate_evidence,
    render_meeting_notes,
    render_summary,
    parse_transcript_segments,
    clean_action_text,
    clean_deadline,
    synthesize_topic_title,
    synthesize_discussion_sentence,
    is_low_salience_text,
)
from app.meet.coordinator import MeetingCoordinator


@pytest.fixture
def temp_dirs(tmp_path):
    notes_dir = tmp_path / "notes"
    summary_dir = tmp_path / "summary"
    notes_dir.mkdir(parents=True, exist_ok=True)
    summary_dir.mkdir(parents=True, exist_ok=True)
    return notes_dir, summary_dir


class TestOllamaServiceUnit:
    """Unit tests for OllamaService prompt construction, mock generation, and fallback."""

    def test_mock_health_check(self):
        service = OllamaService(force_mock=True)
        assert service.check_health() is True
        assert service.list_models() == [settings.gemini_model]

    def test_empty_transcript_notes(self):
        service = OllamaService(force_mock=True)
        notes = service.generate_notes("")
        assert SILENT_MEETING_MESSAGE in notes

        notes_fallback = service.generate_notes("[00:00:00] (No speech recorded)")
        assert SILENT_MEETING_MESSAGE in notes_fallback

    def test_empty_transcript_summary(self):
        service = OllamaService(force_mock=True)
        summary = service.generate_summary("")
        assert SILENT_MEETING_MESSAGE in summary

        summary_fallback = service.generate_summary("[00:00:00] (No speech recorded)")
        assert SILENT_MEETING_MESSAGE in summary_fallback

    def test_mock_notes_generation(self):
        service = OllamaService(force_mock=True)
        sample_transcript = (
            "[00:00:02] Alice: Let's discuss the project roadmap.\n"
            "[00:00:15] Bob: We should deliver Phase 5 by end of day.\n"
            "[00:00:30] Charlie: I will finish the tests.\n"
        )
        notes = service.generate_notes(sample_transcript)
        assert "## Meeting Notes" in notes
        assert "Key Topics Discussed:" in notes
        assert "Important Discussion Points:" in notes
        assert "Action Items:" in notes

    def test_mock_summary_generation(self):
        service = OllamaService(force_mock=True)
        sample_transcript = (
            "[00:00:02] Alice: Let's discuss the project roadmap.\n"
            "[00:00:15] Bob: We should deliver Phase 5 by end of day.\n"
            "[00:00:30] Charlie: I will finish the tests.\n"
        )
        summary = service.generate_summary(sample_transcript)
        assert "## Executive Meeting Summary" in summary
        assert "Overview:" in summary
        assert "Key Takeaways:" in summary
        assert "Next Steps:" in summary

    def test_save_notes_and_summary(self, temp_dirs):
        notes_dir, summary_dir = temp_dirs
        service = OllamaService(force_mock=True)
        
        notes_content = "## Meeting Notes\n- Topic 1\n- Topic 2\n"
        summary_content = "## Summary\n- High level recap\n"

        notes_path, summary_path = service.save_notes_and_summary(
            notes_content, summary_content, notes_dir, summary_dir
        )

        assert notes_path.exists()
        assert summary_path.exists()
        assert notes_path.read_text(encoding="utf-8") == notes_content
        assert summary_path.read_text(encoding="utf-8") == summary_content

    def test_fallback_on_network_failure(self):
        # Service without valid API key reports unhealthy status
        service = OllamaService(api_key="", force_mock=False)
        assert service.check_health() is False

        # When Gemini API call fails, must raise OllamaServiceException (GeminiServiceException)
        # and NOT silently fall back or pretend it succeeded
        sample_transcript = "[00:00:05] Discussion on architecture.\n"
        with pytest.raises(OllamaServiceException):
            service.generate_notes(sample_transcript)

        with pytest.raises(OllamaServiceException):
            service.generate_summary(sample_transcript)


class TestFactualityAndEvidencePipeline:
    """Comprehensive tests for factuality and anti-hallucination scenarios."""

    @pytest.fixture
    def service(self):
        return OllamaService(force_mock=True)

    # TEST 1: Normal discussion -> accurate summary
    def test_1_normal_discussion_accurate_summary(self, service):
        transcript = (
            "[00:00:01] Alice: We are reviewing the frontend UI performance.\n"
            "[00:00:10] Bob: The page render time decreased by 200 milliseconds."
        )
        summary = service.generate_summary(transcript)
        notes = service.generate_notes(transcript)

        assert "frontend UI performance" in summary.lower() or "render time" in summary.lower() or "performance" in summary.lower()
        assert "frontend UI performance" in notes.lower() or "render time" in notes.lower() or "performance" in notes.lower()

    # TEST 2: No action items -> action items must say none explicitly mentioned
    def test_2_no_action_items_empty_state(self, service):
        transcript = (
            "[00:00:01] Alice: Today we just reviewed the architecture diagram.\n"
            "[00:00:10] Bob: Yes, everything looks fine."
        )
        notes = service.generate_notes(transcript)
        summary = service.generate_summary(transcript)

        assert EMPTY_FALLBACK_TEXT in notes
        assert "Follow up on discussed action items" not in notes
        assert "Follow up on discussed action items" not in summary

    # TEST 3: No decisions -> decisions must say none explicitly mentioned
    def test_3_no_decisions_empty_state(self, service):
        transcript = (
            "[00:00:01] Alice: We were wondering about the weather tomorrow.\n"
            "[00:00:05] Bob: It might rain."
        )
        notes = service.generate_notes(transcript)
        assert "Decisions:\n- None explicitly mentioned in the transcript." in notes

    # TEST 4: Suggestion -> must NOT become a decision
    def test_4_suggestion_does_not_become_decision(self, service):
        transcript = (
            "[00:00:01] Alice: Maybe we should consider using PostgreSQL.\n"
            "[00:00:10] Bob: Perhaps, we could think about it next week."
        )
        notes = service.generate_notes(transcript)
        assert "Decisions:\n- None explicitly mentioned in the transcript." in notes
        assert "suggested" in notes.lower() or "postgresql" in notes.lower()

    # TEST 5: Discussion -> must NOT become an action item
    def test_5_discussion_does_not_become_action_item(self, service):
        transcript = (
            "[00:00:01] Alice: Someone should probably send the report.\n"
            "[00:00:10] Bob: Yes, sending reports is important."
        )
        notes = service.generate_notes(transcript)
        assert "Action Items:\n- None explicitly mentioned in the transcript." in notes

    # TEST 6: Explicit action with owner -> extract correctly
    def test_6_explicit_action_with_owner(self, service):
        transcript = (
            "[00:00:01] Charlie: I will write the unit tests for the auth module."
        )
        notes = service.generate_notes(transcript)
        assert "Charlie" in notes or "unit tests" in notes.lower()
        assert "- [ ]" in notes

    # TEST 7: Explicit deadline -> preserve correctly
    def test_7_explicit_deadline_preserved(self, service):
        transcript = (
            "[00:00:01] Alice: I will submit the security audit by tomorrow."
        )
        notes = service.generate_notes(transcript)
        assert "tomorrow" in notes.lower()

    # TEST 8: No deadline -> do not invent one
    def test_8_no_deadline_not_invented(self, service):
        transcript = (
            "[00:00:01] Bob: I will update the documentation."
        )
        notes = service.generate_notes(transcript)
        assert "update the documentation" in notes.lower()
        for forbidden in ["by friday", "by monday", "by tomorrow", "by eod", "by end of day"]:
            assert forbidden not in notes.lower()

    # TEST 9: Transcript with unrelated/general statements -> do not invent a topic
    def test_9_general_statements_no_invented_topic(self, service):
        transcript = (
            "[00:00:01] Alice: Hello everyone, can you hear me?\n"
            "[00:00:05] Bob: Yes, loud and clear."
        )
        notes = service.generate_notes(transcript)
        assert "financial review" not in notes.lower()
        assert "product roadmap" not in notes.lower()

    # TEST 10: Short transcript -> do not fabricate missing information
    def test_10_short_transcript_no_fabrication(self, service):
        transcript = "[00:00:02] Alice: Meeting adjourned."
        notes = service.generate_notes(transcript)
        summary = service.generate_summary(transcript)
        assert "Decisions:\n- None explicitly mentioned in the transcript." in notes
        assert "Action Items:\n- None explicitly mentioned in the transcript." in notes

    # TEST 11: Long transcript -> summary should remain grounded
    def test_11_long_transcript_grounded(self, service):
        transcript_lines = [
            f"[00:{i:02d}:00] Speaker {i%3}: Discussion point number {i} regarding feature {i}."
            for i in range(20)
        ]
        transcript = "\n".join(transcript_lines)
        summary = service.generate_summary(transcript)
        assert "Executive Meeting Summary" in summary

    # TEST 12: Transcript containing ambiguous language -> preserve uncertainty
    def test_12_ambiguous_language_preserved(self, service):
        raw_transcript = "[00:00:05] Dave: It is possible that the server had a network glitch."
        evidence = extract_evidence_deterministic(raw_transcript)
        assert len(evidence.decisions) == 0
        
        hallucinated_evidence = MeetingEvidence(
            decisions=[DecisionEvidence(content="The server definitely failed due to a glitch", evidence="It is possible that the server had a network glitch.")]
        )
        validated = validate_evidence(hallucinated_evidence, raw_transcript)
        assert len(validated.decisions) == 0


class TestMeetingSalienceAndQuality:
    """Tests specifically validating meeting-level salience, grouping, and filtering of non-salient noise."""

    @pytest.fixture
    def service(self):
        return OllamaService(force_mock=True)

    def test_salience_greetings_and_filler_ignored(self):
        """Greetings, pleasantries, filler, and acknowledgements are flagged as low salience."""
        assert is_low_salience_text("Good morning, Emma! Are you ready for the meeting?") is True
        assert is_low_salience_text("Let's begin.") is True
        assert is_low_salience_text("Almost!") is True
        assert is_low_salience_text("Great.") is True
        assert is_low_salience_text("That's quite a big group!") is True
        assert is_low_salience_text("It is.") is True
        assert is_low_salience_text("Definitely.") is True
        assert is_low_salience_text("That sounds professional!") is True
        assert is_low_salience_text("I'd like to start by is a very useful meeting phrase.") is True

    def test_completed_actions_are_not_future_action_items(self):
        """Past completed statements ('I updated sales figures') are NOT future action items."""
        raw_transcript = "[00:00:14] Emma: I updated the sales figures and added a slide about customer feedback."
        evidence = extract_evidence_deterministic(raw_transcript)
        assert len(evidence.action_items) == 0

    def test_meeting_goals_are_not_decisions(self):
        """Meeting intention or purpose ('We need to finish with some clear decisions') is not a decision."""
        raw_transcript = "[00:00:43] Speaker: We need to finish with some clear decisions."
        evidence = extract_evidence_deterministic(raw_transcript)
        assert len(evidence.decisions) == 0

    def test_answered_questions_are_not_open_questions(self):
        """Questions answered in the surrounding context are not open questions."""
        evidence = MeetingEvidence(
            open_questions=["What's the main goal?", "Who is joining the meeting?"]
        )
        validated = validate_evidence(evidence, "What's the main goal? We need to review results.")
        assert len(validated.open_questions) == 0

    def test_real_regression_transcript_salience(self, service):
        """
        The definitive behavioral regression test based on the real meeting transcript.
        Verifies that greetings/filler do not become topics and meaningful meeting content is extracted.
        """
        transcript = (
            "[00:00:04] Let's begin.\n"
            "[00:00:05] Good morning, Emma! Are you ready for the meeting?\n"
            "[00:00:08] Almost! I've just reviewed the presentation one more time.\n"
            "[00:00:12] Great. Did you make any changes?\n"
            "[00:00:14] Yes. I updated the sales figures and added a slide about our customer feedback.\n"
            "[00:00:19] Good. I think that will be useful because customer feedback is one of the main things we need to discuss today.\n"
            "[00:00:25] I agree. Do you know who is joining the meeting?\n"
            "[00:00:29] The marketing team, the sales team and two people from finance. Sarah will also join because she is leading the new project.\n"
            "[00:00:37] That's quite a big group!\n"
            "[00:00:39] It is but I think we can keep the meeting focused.\n"
            "[00:00:42] What's the main goal?\n"
            "[00:00:43] We need to review our results from last month, discuss the current problems and agree on our priorities for the next month. So we need to finish with some clear decisions?\n"
            "[00:00:54] Exactly! We don't want to have a meeting where everyone talks for an hour and nobody knows what happens next.\n"
            "[00:01:04] Definitely. Okay, the meeting is starting now.\n"
            "[00:01:08] Good morning everyone thank you for joining us today.\n"
            "[00:01:12] Thanks for organizing the meeting you're welcome I'd like to start by briefly explaining what we'd like to achieve today.\n"
            "[00:01:19] That sounds professional!\n"
            "[00:01:21] I'd like to start by is a very useful meeting phrase.\n"
            "[00:01:25] Yes, you can use it when you want to introduce the first part of the meeting."
        )

        notes = service.generate_notes(transcript)
        summary = service.generate_summary(transcript)

        # 1. FORBIDDEN: Pleasantries, filler, and acknowledgements MUST NOT be topics
        forbidden_topics = [
            "Let's begin",
            "Good morning",
            "Are you ready",
            "Almost",
            "Great",
            "That's quite a big group",
            "It is",
            "Definitely",
            "That sounds professional",
            "Useful meeting phrase",
        ]
        for forbidden in forbidden_topics:
            assert f"- {forbidden}" not in notes
            assert f"- {forbidden}" not in summary

        # 2. Meaningful meeting topics/discussion MUST be present
        assert "results" in notes.lower() or "priorities" in notes.lower() or "customer feedback" in notes.lower() or "sales figures" in notes.lower()
        assert "results" in summary.lower() or "priorities" in summary.lower() or "customer feedback" in summary.lower()

        # 3. No false decisions
        assert "Decisions:\n- None explicitly mentioned in the transcript." in notes

        # 4. No false action items (completed past updates are NOT action items)
        assert "Action Items:\n- None explicitly mentioned in the transcript." in notes
        assert "Next Steps:\n- None explicitly mentioned in the transcript." in summary


class TestCoordinatorEndToEndPipeline:
    """Tests the MeetingCoordinator transitioning through all states including notes & summary."""

    @pytest.mark.asyncio
    async def test_coordinator_full_lifecycle(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
        test_db_file = tmp_path / "test_notes.db"
        monkeypatch.setattr(db, "db_path", test_db_file)
        db.init_db()

        meeting = db.create_meeting(meet_url="https://meet.google.com/xyz-abcd-efg")
        meeting_id = meeting.id

        class MockBrowser:
            def __init__(self, headless=False):
                pass
            async def launch(self):
                return self
            async def get_or_create_page(self):
                return MagicMock()
            async def close(self):
                pass

        class MockJoiner:
            def __init__(self, display_name=None):
                pass
            async def join(self, page, meet_url):
                pass

        class MockMonitor:
            def __init__(self, page):
                pass
            async def monitor_until_end(self):
                pass
            def request_stop(self):
                pass

        mock_audio_capture_obj = MagicMock()
        meeting_audio_file = tmp_path / "data" / "meetings" / meeting_id / "audio" / "meeting.wav"
        meeting_audio_file.parent.mkdir(parents=True, exist_ok=True)
        with open(meeting_audio_file, "wb") as f:
            f.write(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00")

        mock_audio_capture_obj.start.return_value = meeting_audio_file
        mock_audio_capture_obj.stop.return_value = meeting_audio_file
        mock_audio_capture_obj.is_recording = True

        coord_mod = sys.modules["app.meet.coordinator"]

        mock_whisper = MagicMock()
        mock_whisper.transcribe.return_value = {
            "text": "[00:00:01] Hello everyone, let's review today's action items.",
            "language": "en",
            "duration": 5.0,
            "segments": [
                {"start": 1.0, "end": 5.0, "text": "Hello everyone, let's review today's action items."}
            ]
        }
        def mock_save(res, target_dir):
            target_dir.mkdir(parents=True, exist_ok=True)
            t_txt = target_dir / "transcript.txt"
            t_json = target_dir / "transcript.json"
            t_txt.write_text(res["text"], encoding="utf-8")
            t_json.write_text(json.dumps(res), encoding="utf-8")
            return t_txt, t_json

        mock_whisper.save_transcript_files = mock_save

        mock_ollama = OllamaService(force_mock=True)

        monkeypatch.setattr(coord_mod, "MeetBrowser", MockBrowser)
        monkeypatch.setattr(coord_mod, "MeetJoiner", MockJoiner)
        monkeypatch.setattr(coord_mod, "MeetMonitor", MockMonitor)
        monkeypatch.setattr("app.processing.transcriber", mock_whisper)
        monkeypatch.setattr("app.processing.ollama_service", mock_ollama)

        orig_audio_init = coord_mod.AudioCapture.__init__
        def mock_audio_init(self, output_path, device_index=None, force_mock=False):
            orig_audio_init(self, output_path=output_path, device_index=device_index, force_mock=True)

        monkeypatch.setattr(coord_mod.AudioCapture, "__init__", mock_audio_init)

        coordinator_instance = MeetingCoordinator()
        await coordinator_instance._run_pipeline(meeting_id, "https://meet.google.com/xyz-abcd-efg")

        updated = db.get_meeting(meeting_id)
        assert updated is not None
        assert updated.status == BotState.COMPLETED
        assert updated.audio_path is not None
        assert updated.transcript_txt_path is not None
        assert updated.notes_path is not None
        assert updated.summary_path is not None

        assert Path(updated.notes_path).exists()
        assert Path(updated.summary_path).exists()
        assert "Meeting Notes" in Path(updated.notes_path).read_text(encoding="utf-8")
        assert "Executive Meeting Summary" in Path(updated.summary_path).read_text(encoding="utf-8")


class TestApiNotesAndSummaryEndpoints:
    """Tests GET /meetings/{id}/notes and GET /meetings/{id}/summary API routes."""

    @pytest.fixture
    def client(self):
        return TestClient(app)

    def test_get_notes_and_summary_success(self, client, tmp_path, monkeypatch):
        meeting = db.create_meeting(meet_url="https://meet.google.com/abc-defg-hij")
        
        notes_file = tmp_path / "notes.md"
        summary_file = tmp_path / "summary.md"
        notes_file.write_text("## Meeting Notes\n- Key Point 1\n", encoding="utf-8")
        summary_file.write_text("## Summary\n- Key Takeaway 1\n", encoding="utf-8")

        db.update_artifacts(
            meeting.id,
            notes_path=str(notes_file),
            summary_path=str(summary_file)
        )

        res_notes = client.get(f"/meetings/{meeting.id}/notes")
        assert res_notes.status_code == 200
        data_notes = res_notes.json()
        assert data_notes["available"] is True
        assert "Key Point 1" in data_notes["notes"]

        res_summary = client.get(f"/meetings/{meeting.id}/summary")
        assert res_summary.status_code == 200
        data_summary = res_summary.json()
        assert data_summary["available"] is True
        assert "Key Takeaway 1" in data_summary["summary"]

    def test_get_notes_not_found(self, client):
        res = client.get("/meetings/nonexistent-id/notes")
        assert res.status_code == 404

    def test_get_summary_not_found(self, client):
        res = client.get("/meetings/nonexistent-id/summary")
        assert res.status_code == 404
