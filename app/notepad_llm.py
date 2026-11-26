"""Thin LLM wrapper for the notepad features. Monkeypatch `call_llm` in tests."""
from app.summarization.gemini_service import GeminiServiceException
from app.summarization.ollama_service import ollama_service


class LLMUnavailable(Exception):
    """Raised when no LLM key is configured or the call fails."""


def call_llm(prompt: str) -> str:
    if not getattr(ollama_service, "api_key", None):
        raise LLMUnavailable("AI is not configured: set GEMINI_API_KEY to enable enhance and chat.")
    try:
        return ollama_service._call_gemini(prompt)
    except GeminiServiceException as e:
        raise LLMUnavailable(f"AI request failed: {e}") from e
