"""Unit tests for GeminiService._call_gemini retry and fallback behavior."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.genai import errors as genai_errors

from app.summarization.gemini_service import GeminiService, GeminiServiceException


def _make_service(fallback_model: str = "") -> GeminiService:
    svc = GeminiService(api_key="test-key", model="gemini-primary", fallback_model=fallback_model)
    svc._client = MagicMock()
    return svc


def test_retry_503_then_success(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.summarization.gemini_service.time.sleep", sleeps.append)

    svc = _make_service()
    svc._client.models.generate_content.side_effect = [
        genai_errors.ServerError(503, {"error": {"code": 503, "message": "Service unavailable"}}),
        SimpleNamespace(text="  ok response  "),
    ]

    result = svc._call_gemini("hello")

    assert result == "ok response"
    assert sleeps == [2]
    assert [c.kwargs["model"] for c in svc._client.models.generate_content.call_args_list] == [
        "gemini-primary",
        "gemini-primary",
    ]


def test_three_503s_then_fallback_success(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.summarization.gemini_service.time.sleep", sleeps.append)

    svc = _make_service(fallback_model="gemini-fallback")
    err = genai_errors.ServerError(503, {"error": {"code": 503, "message": "Busy"}})
    svc._client.models.generate_content.side_effect = [
        err,
        err,
        err,
        SimpleNamespace(text="fallback ok"),
    ]

    result = svc._call_gemini("hello")

    assert result == "fallback ok"
    assert sleeps == [2, 5]
    assert [c.kwargs["model"] for c in svc._client.models.generate_content.call_args_list] == [
        "gemini-primary",
        "gemini-primary",
        "gemini-primary",
        "gemini-fallback",
    ]


def test_three_503s_with_no_fallback_raises(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.summarization.gemini_service.time.sleep", sleeps.append)

    svc = _make_service(fallback_model="")
    err = genai_errors.ServerError(503, {"error": {"code": 503, "message": "Busy"}})
    svc._client.models.generate_content.side_effect = [err, err, err]

    with pytest.raises(GeminiServiceException):
        svc._call_gemini("hello")

    assert sleeps == [2, 5]
    assert svc._client.models.generate_content.call_count == 3


def test_400_is_not_retried(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.summarization.gemini_service.time.sleep", sleeps.append)

    svc = _make_service(fallback_model="gemini-fallback")
    svc._client.models.generate_content.side_effect = genai_errors.ClientError(
        400, {"error": {"code": 400, "message": "Bad request"}}
    )

    with pytest.raises(GeminiServiceException):
        svc._call_gemini("hello")

    assert sleeps == []
    assert svc._client.models.generate_content.call_count == 1
