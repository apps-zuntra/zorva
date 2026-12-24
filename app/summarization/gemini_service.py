"""Google Gemini API service for generating evidence-grounded meeting notes and summaries."""
import logging
import json
import re
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from app.config import settings
from app.summarization.base import BaseSummarizationService
from app.summarization.evidence import (
    EMPTY_FALLBACK_TEXT,
    EMPTY_DECISIONS_TEXT,
    EMPTY_ACTIONS_TEXT,
    EMPTY_NEXT_STEPS_TEXT,
    MeetingEvidence,
    ActionItemEvidence,
    DecisionEvidence,
    DiscussionPointEvidence,
    extract_evidence_deterministic,
    parse_transcript_segments,
    validate_evidence,
    render_meeting_notes,
    render_summary,
)

logger = logging.getLogger(__name__)

SILENT_MEETING_MESSAGE = "No summary, as the meeting was silent"

EVIDENCE_EXTRACTION_PROMPT = """You are a strict, highly salient AI meeting evidence extractor.
Analyze the following meeting transcript and extract ONLY high-salience, meaningful meeting information.

CRITICAL SALIENCE & FACTUALITY RULES:
1. MEANINGFUL CONTENT ONLY:
   - Extract: core meeting objectives, substantive project/product/business discussions, problems, explicit proposals, confirmed decisions, explicit future assignments with owners/deadlines, genuinely unresolved questions.
   - IGNORE COMPLETELY: greetings ("Good morning"), farewells, pleasantries, acknowledgements ("Great", "Definitely", "Almost", "It is"), conversational reactions ("That's quite a big group", "That sounds professional"), meta-commentary ("'I'd like to start by' is a useful phrase"), generic opening filler ("Let's begin").
2. GROUP RELATED STATEMENTS:
   - Combine related statements into unified concepts (e.g. updated sales figures and customer feedback slide discussed as meeting priorities). Do NOT create one topic per sentence.
3. COMPLETED ACTIONS vs ACTION ITEMS:
   - Completed past statements ("I updated sales figures", "I added a slide") are past facts, NOT future action items. Action items MUST be future tasks/commitments.
4. ANSWERED QUESTIONS vs OPEN QUESTIONS:
   - If a question was answered in the transcript (e.g. "What's the main goal?" -> "Review results from last month..."), it is NOT an open question. Leave open_questions empty unless genuinely unresolved.
5. SUGGESTIONS vs DECISIONS vs GOALS:
   - "I think we should...", "Maybe we should..." -> suggestion/discussion point.
   - "We need to finish with clear decisions" -> meeting goal, NOT a decision.
   - Only confirmed agreements count as decisions.
6. EMPTY CATEGORIES:
   - If there are no explicit decisions, leave "decisions": []
   - If there are no explicit action items, leave "action_items": []
   - If there are no explicit next steps, leave "next_steps": []
   - If there are no open questions, leave "open_questions": []

Respond ONLY with valid JSON matching this schema:
{{
  "topics": ["Concise Noun Phrase Topic 1", "Concise Noun Phrase Topic 2"],
  "discussion_points": [
    {{"content": "Concise natural summary of discussion point", "modality": "discussed|suggested|proposed", "speaker": "Speaker Name or null", "evidence": "supporting transcript quote"}}
  ],
  "decisions": [
    {{"content": "Explicit decision description", "evidence": "supporting transcript quote"}}
  ],
  "action_items": [
    {{"content": "Future action description", "owner": "Owner Name or null", "deadline": "Deadline or null", "evidence": "supporting transcript quote"}}
  ],
  "next_steps": ["Explicit future next step"],
  "open_questions": ["Genuinely unresolved question"]
}}

---
Transcript:
{transcript}
"""


def is_silent_or_empty_transcript(transcript: str) -> bool:
    """Checks whether the transcript has no actual conversation or speech."""
    if not transcript or not transcript.strip():
        return True

    clean = transcript.strip()
    lower = clean.lower()

    silence_markers = [
        "no speech recorded",
        "no speech detected",
        "no audio recorded",
        "meeting was silent",
        "(silence)",
        "(no speech",
        "[no speech",
    ]
    if any(marker in lower for marker in silence_markers):
        return True

    # Strip timestamps like [00:00:00] or [00:00:00 -> 00:00:05]
    text_only = re.sub(r"\[\d{2}:\d{2}:\d{2}(?:\s*->\s*\d{2}:\d{2}:\d{2})?\]", "", clean).strip()

    # Filter out common Whisper hallucination tokens on silent audio
    tokens = [
        w for w in re.findall(r"\b\w+\b", text_only.lower())
        if w not in ("you", "thank", "thanks", "subtitles", "by", "the", "a", "an", "bye", "okay", "yeah", "so")
    ]
    if len(tokens) < 3:
        return True

    return False


class GeminiServiceException(Exception):
    """Base exception for Gemini API errors."""
    pass


class GeminiService(BaseSummarizationService):
    """Communicates with the Google Gemini API for LLM inference with deterministic fallback."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        force_mock: bool = False,
        fallback_model: Optional[str] = None,
    ):
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.fallback_model = (fallback_model if fallback_model is not None else settings.gemini_fallback_model).strip()
        self.force_mock = force_mock
        self._client = None  # Lazy-initialised on first real call

    def _get_client(self):
        """Lazily initialise and return the google.genai Client."""
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise GeminiServiceException(
                "GEMINI_API_KEY is not set. Add it to your .env file or environment."
            )
        try:
            from google import genai  # type: ignore
            self._client = genai.Client(api_key=self.api_key)
            return self._client
        except ImportError as e:
            raise GeminiServiceException(
                "google-genai package is not installed. Run: pip install google-genai"
            ) from e

    # ------------------------------------------------------------------
    # BaseSummarizationService interface
    # ------------------------------------------------------------------

    def check_health(self) -> bool:
        """Return True if the Gemini API key is configured and the SDK is importable."""
        if self.force_mock:
            return True
        if not self.api_key:
            return False
        try:
            from google import genai  # type: ignore  # noqa: F401
            return True
        except ImportError:
            return False

    def list_models(self) -> List[str]:
        """Return the configured Gemini model name as a single-element list."""
        return [self.model]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    _TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
    _RETRY_DELAYS = (2, 5)

    @staticmethod
    def _error_status_code(exc: Exception) -> Optional[int]:
        code = getattr(exc, "code", None)
        if isinstance(code, int):
            return code
        status_code = getattr(exc, "status_code", None)
        return status_code if isinstance(status_code, int) else None

    def _call_gemini(self, prompt: str) -> str:
        """Execute a text-generation call against the Gemini API with retry and fallback."""
        client = self._get_client()
        from google.genai import types as genai_types  # type: ignore
        config = genai_types.GenerateContentConfig(temperature=0.0, candidate_count=1)

        def _invoke(model_name: str) -> str:
            logger.info(f"Sending prompt to Gemini model '{model_name}'...")
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            text = response.text.strip()
            logger.info(f"Gemini generation completed ({len(text)} chars).")
            return text

        last_err: Optional[Exception] = None
        for attempt in range(len(self._RETRY_DELAYS) + 1):
            try:
                return _invoke(self.model)
            except Exception as e:
                last_err = e
                code = self._error_status_code(e)
                if code not in self._TRANSIENT_STATUS_CODES:
                    raise GeminiServiceException(f"Gemini API inference error: {e}") from e
                if attempt < len(self._RETRY_DELAYS):
                    delay = self._RETRY_DELAYS[attempt]
                    logger.warning(f"Gemini transient error (HTTP {code}); retrying in {delay}s...")
                    time.sleep(delay)

        if self.fallback_model and self.fallback_model != self.model:
            logger.warning(f"Gemini model '{self.model}' exhausted retries; trying fallback '{self.fallback_model}'...")
            try:
                return _invoke(self.fallback_model)
            except Exception as e:
                raise GeminiServiceException(f"Gemini API inference error: {e}") from e

        raise GeminiServiceException(f"Gemini API inference error: {last_err}") from last_err

    def _parse_llm_json_evidence(self, raw_json: str, raw_transcript: str) -> Optional[MeetingEvidence]:
        """Parse structured JSON from Gemini into MeetingEvidence, handling markdown fences."""
        clean = raw_json.strip()
        if clean.startswith("```"):
            clean = re.sub(r"^```(?:json)?\s*", "", clean)
            clean = re.sub(r"\s*```$", "", clean)
            clean = clean.strip()

        try:
            data = json.loads(clean)
        except Exception as e:
            logger.warning(f"Could not parse Gemini JSON evidence: {e}")
            return None

        if not isinstance(data, dict):
            return None

        topics = [str(t) for t in data.get("topics", []) if t]

        points = []
        for p in data.get("discussion_points", []):
            if isinstance(p, dict) and p.get("content"):
                points.append(
                    DiscussionPointEvidence(
                        content=str(p["content"]),
                        modality=str(p.get("modality", "discussed")),
                        speaker=p.get("speaker"),
                        evidence=str(p.get("evidence", "")),
                    )
                )

        decisions = []
        for d in data.get("decisions", []):
            if isinstance(d, dict) and d.get("content"):
                decisions.append(
                    DecisionEvidence(
                        content=str(d["content"]),
                        evidence=str(d.get("evidence", "")),
                    )
                )

        action_items = []
        for a in data.get("action_items", []):
            if isinstance(a, dict) and a.get("content"):
                action_items.append(
                    ActionItemEvidence(
                        content=str(a["content"]),
                        owner=a.get("owner"),
                        deadline=a.get("deadline"),
                        evidence=str(a.get("evidence", "")),
                    )
                )

        next_steps = [str(ns) for ns in data.get("next_steps", []) if ns]
        open_questions = [str(q) for q in data.get("open_questions", []) if q]

        raw_evidence = MeetingEvidence(
            topics=topics,
            discussion_points=points,
            decisions=decisions,
            action_items=action_items,
            next_steps=next_steps,
            open_questions=open_questions,
        )

        return validate_evidence(raw_evidence, raw_transcript)

    # ------------------------------------------------------------------
    # Core pipeline
    # ------------------------------------------------------------------

    def extract_meeting_evidence(self, transcript: str) -> MeetingEvidence:
        """
        Extract validated meeting evidence from transcript using Gemini API (if available)
        or deterministic evidence extraction in mock mode.
        """
        clean_transcript = transcript.strip()
        if self.force_mock:
            return extract_evidence_deterministic(clean_transcript)

        prompt = EVIDENCE_EXTRACTION_PROMPT.format(transcript=clean_transcript)
        llm_response = self._call_gemini(prompt)
        evidence = self._parse_llm_json_evidence(llm_response, clean_transcript)
        if evidence is not None:
            return evidence

        raise GeminiServiceException(
            "Failed to parse structured evidence JSON from Gemini API response."
        )

    def generate_notes(self, transcript: str) -> str:
        """Generate structured meeting notes strictly grounded in transcript evidence."""
        if is_silent_or_empty_transcript(transcript):
            return SILENT_MEETING_MESSAGE

        clean_transcript = transcript.strip()
        evidence = self.extract_meeting_evidence(clean_transcript)
        return render_meeting_notes(evidence)

    def generate_summary(self, transcript: str) -> str:
        """Generate concise summary strictly grounded in transcript evidence."""
        if is_silent_or_empty_transcript(transcript):
            return SILENT_MEETING_MESSAGE

        clean_transcript = transcript.strip()
        evidence = self.extract_meeting_evidence(clean_transcript)
        return render_summary(evidence)

    def save_notes_and_summary(
        self,
        notes_content: str,
        summary_content: str,
        notes_dir: Path,
        summary_dir: Path,
    ) -> Tuple[Path, Path]:
        """Save notes.md and summary.md to their respective directories."""
        n_dir = Path(notes_dir)
        s_dir = Path(summary_dir)
        n_dir.mkdir(parents=True, exist_ok=True)
        s_dir.mkdir(parents=True, exist_ok=True)

        notes_file = n_dir / "notes.md"
        summary_file = s_dir / "summary.md"

        notes_file.write_text(notes_content, encoding="utf-8")
        summary_file.write_text(summary_content, encoding="utf-8")

        logger.info(f"Saved artifacts -> Notes: {notes_file}, Summary: {summary_file}")
        return notes_file, summary_file
