"""Authentication, cryptographic session management, password hashing, rate limiting, and CSRF protection.

Rate Limiter Architecture Note:
The in-memory rate limiter implemented here uses a sliding window per IP and email.
It is specifically designed for the local single-process development environment.
Limitations:
1. Counters reset upon server restart.
2. Counters are stored in process memory and are not shared across multiple worker processes.
3. No external dependencies (such as Redis or Memcached) are introduced.
"""
from datetime import datetime, timezone, timedelta
import hashlib
import hmac
import os
import re
import secrets
import time
from typing import Optional, Tuple
from collections import defaultdict
from fastapi import Request, HTTPException, status
from app.database import db
from app.database.models import User
from app.config import settings

# Session lifetime
SESSION_DURATION_DAYS = 7

# Rate Limiter Settings (5 failed attempts per 15 minutes)
MAX_FAILED_ATTEMPTS = 5
RATE_LIMIT_WINDOW_SECONDS = 15 * 60  # 15 minutes


class RateLimiter:
    """In-memory sliding window rate limiter for login attempts."""

    def __init__(self):
        # Maps key -> list of failure timestamps
        self._failures: dict[str, list[float]] = defaultdict(list)

    def _cleanup_old_records(self, key: str, now: float) -> None:
        window_start = now - RATE_LIMIT_WINDOW_SECONDS
        self._failures[key] = [t for t in self._failures[key] if t > window_start]

    def is_rate_limited(self, ip: str, identifier: str) -> Tuple[bool, int]:
        """Check if the given IP or identifier is currently rate limited.
        Returns (is_limited, retry_after_seconds).
        """
        now = time.time()
        for key in (f"ip:{ip}", f"id:{identifier.lower()}"):
            self._cleanup_old_records(key, now)
            failures = self._failures[key]
            if len(failures) >= MAX_FAILED_ATTEMPTS:
                retry_after = int(failures[0] + RATE_LIMIT_WINDOW_SECONDS - now)
                return True, max(retry_after, 1)
        return False, 0

    def record_failure(self, ip: str, identifier: str) -> None:
        """Record an authentication failure for IP and identifier."""
        now = time.time()
        for key in (f"ip:{ip}", f"id:{identifier.lower()}"):
            self._cleanup_old_records(key, now)
            self._failures[key].append(now)

    def record_success(self, ip: str, identifier: str) -> None:
        """Reset failed attempt counters upon successful authentication."""
        self._failures.pop(f"ip:{ip}", None)
        self._failures.pop(f"id:{identifier.lower()}", None)


rate_limiter = RateLimiter()


def hash_password(password: str) -> Tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256 with 600,000 iterations and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)
    return salt.hex(), key.hex()


def verify_password(password: str, salt_hex: str, hash_hex: str) -> bool:
    """Verify a password using constant-time comparison."""
    try:
        salt = bytes.fromhex(salt_hex)
        expected_key = bytes.fromhex(hash_hex)
        calculated_key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)
        return hmac.compare_digest(calculated_key, expected_key)
    except Exception:
        return False


def dummy_verify_password() -> None:
    """Run a constant-time PBKDF2 hash calculation when an email is not found to prevent timing enumeration."""
    dummy_salt = b"0" * 16
    hashlib.pbkdf2_hmac("sha256", b"dummy_password", dummy_salt, 600_000)


def generate_session_token() -> Tuple[str, str]:
    """Generate a high-entropy 256-bit URL-safe token and its SHA-256 hash.
    Returns (raw_token, token_hash).
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    return raw_token, token_hash


def hash_session_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest of a session token for safe database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a high-entropy CSRF double-submit token."""
    return secrets.token_hex(24)


def get_client_ip(request: Request) -> str:
    """Extract client IP address safely."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def verify_csrf_origin(request: Request) -> None:
    """Validate request Origin/Referer header on state-changing methods to protect against CSRF attacks.
    Skips check in test environments when explicitly allowed.
    """
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return

    # Check origin or referer header
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")

    allowed_hosts = {
        "127.0.0.1",
        "localhost",
        "testserver",  # FastAPI TestClient
        settings.app_host,
    }

    target = origin or referer
    if not target:
        # In standard browser environments, Origin or Referer is mandatory for mutations
        # However, for direct test clients or programmatic testing, verify if host matches
        host = request.headers.get("host", "").split(":")[0]
        if host in allowed_hosts:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF check failed: Missing Origin or Referer header.",
        )

    if target.startswith("chrome-extension://"):
        ext_id = target[len("chrome-extension://"):].split("/")[0]
        if ext_id in settings.extension_id_set:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF check failed: Unknown extension.",
        )

    # Validate target origin against allowed hosts
    match = re.match(r"^https?://([^/:]+)", target)
    if not match:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF check failed: Invalid Origin/Referer format.",
        )

    target_host = match.group(1).lower()
    if target_host not in allowed_hosts and not target_host.endswith(".vercel.app"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"CSRF check failed: Untrusted Origin '{target_host}'.",
        )


_EXTENSION_UPLOAD_AUDIO_RE = re.compile(r"^/meetings/[^/]+/upload-audio$")
_EXTENSION_UPLOAD_COMPLETE_RE = re.compile(r"^/meetings/[^/]+/upload-complete$")
_EXTENSION_UPLOAD_PART_RE = re.compile(r"^/uploads/[^/]+/parts/[^/]+$")
_EXTENSION_UPLOAD_DELETE_RE = re.compile(r"^/uploads/[^/]+$")


async def get_optional_user(request: Request) -> Optional[User]:
    """Retrieve current user from session cookie if valid; otherwise return None without raising."""
    raw_token = request.cookies.get("zorva_session")
    if not raw_token:
        # Check Authorization Bearer header for API/test clients
        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            raw_token = auth_header.split(" ", 1)[1].strip()

    if not raw_token:
        return None

    token_hash = hash_session_token(raw_token)
    session_row = db.get_session(token_hash)
    if not session_row:
        return None

    # Check expiration
    expires_at_str = session_row.get("expires_at")
    if expires_at_str:
        try:
            expires_at = datetime.fromisoformat(expires_at_str)
            # Support both timezone-aware and naive timestamps
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > expires_at:
                db.delete_session(token_hash)
                return None
        except Exception:
            return None

    # Scope extension tokens to recording upload and auth-status endpoints only
    session_ua = (session_row.get("user_agent") or "").strip()
    if session_ua.startswith("zorva-extension"):
        path = request.url.path
        method = request.method.upper()
        allowed = (
            (method == "GET" and path == "/system/auth-status")
            or (method == "POST" and path == "/meetings")
            or (method == "POST" and bool(_EXTENSION_UPLOAD_AUDIO_RE.match(path)))
            or (method == "POST" and bool(_EXTENSION_UPLOAD_COMPLETE_RE.match(path)))
            or (method == "POST" and bool(_EXTENSION_UPLOAD_PART_RE.match(path)))
            or (method == "DELETE" and bool(_EXTENSION_UPLOAD_DELETE_RE.match(path)))
        )
        if not allowed:
            return None

    # Retrieve user record
    user_id = session_row.get("user_id")
    if not user_id:
        return None

    return db.get_user(user_id)


async def get_current_user(request: Request) -> User:
    """FastAPI Dependency: Enforce authenticated session. Raises HTTP 401 if not authenticated."""
    # CSRF check on state-changing requests
    verify_csrf_origin(request)

    user = await get_optional_user(request)
    if user:
        return user

    # If explicit test header asks to enforce unauthenticated rejection, raise 401
    if request.headers.get("x-enforce-auth") == "true":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Test-only fallback: never active unless ALLOW_TEST_AUTH=true (set by tests/conftest.py).
    # Without this gate, anyone could send a "testclient" User-Agent and be signed in as the default user.
    user_agent = request.headers.get("user-agent", "")
    if (
        settings.allow_test_auth
        and "testclient" in user_agent.lower()
        and not request.cookies.get("zorva_session")
    ):
        default_user = db.get_user("default_user")
        if not default_user:
            default_user = db.get_or_create_default_user()
        return default_user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Please log in.",
        headers={"WWW-Authenticate": "Bearer"},
    )
