"""Backward-compatibility shim: re-exports GeminiService under the legacy OllamaService names.

All existing imports of OllamaService / OllamaServiceException / ollama_service / SILENT_MEETING_MESSAGE
continue to work unchanged. The actual implementation now lives in gemini_service.py.
"""
from app.summarization.gemini_service import (
    GeminiService as OllamaService,
    GeminiServiceException as OllamaServiceException,
    GeminiService,
    GeminiServiceException,
    SILENT_MEETING_MESSAGE,
    EVIDENCE_EXTRACTION_PROMPT,
    is_silent_or_empty_transcript,
)

__all__ = [
    "OllamaService",
    "OllamaServiceException",
    "GeminiService",
    "GeminiServiceException",
    "SILENT_MEETING_MESSAGE",
    "EVIDENCE_EXTRACTION_PROMPT",
    "is_silent_or_empty_transcript",
]

# Module-level singleton — same name as before so coordinator.py / routes.py keep working.
ollama_service = OllamaService()
