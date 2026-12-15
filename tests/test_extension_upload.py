"""Automated tests verifying browser extension CSRF origin validation."""

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.auth import verify_csrf_origin
from app.config import settings


def make_post_request(origin: str, host: str = "localhost:8000") -> Request:
    """Build a minimal POST Request from a hand-made ASGI scope."""
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/meetings",
        "headers": [
            (b"origin", origin.encode("latin-1")),
            (b"host", host.encode("latin-1")),
        ],
    }
    return Request(scope)


def test_csrf_allows_listed_extension(monkeypatch):
    monkeypatch.setattr(settings, "extension_ids", "abc")
    request = make_post_request("chrome-extension://abc")
    verify_csrf_origin(request)


def test_csrf_blocks_unknown_extension(monkeypatch):
    monkeypatch.setattr(settings, "extension_ids", "abc")
    request = make_post_request("chrome-extension://zzz")
    with pytest.raises(HTTPException) as exc_info:
        verify_csrf_origin(request)
    assert exc_info.value.status_code == 403
    assert "Unknown extension" in exc_info.value.detail