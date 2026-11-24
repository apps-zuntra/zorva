"""Automated test suite verifying authentication-based meeting ownership and cross-user isolation."""

import pytest
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient

from app.main import app
from app.database import db
from app.config import settings
from app.api.auth import rate_limiter, hash_session_token


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    """Isolate database to temporary directory per test."""
    temp_db_path = tmp_path / "test_ownership.db"
    temp_meetings_dir = tmp_path / "meetings"
    temp_meetings_dir.mkdir(parents=True, exist_ok=True)

    db.db_path = temp_db_path
    settings.data_dir = str(tmp_path)
    db.init_db()
    # Reset in-memory rate limiter between tests
    rate_limiter._failures.clear()
    yield


@pytest.fixture
def client():
    return TestClient(app)


def signup_user(client: TestClient, email: str, password: str, full_name: str = "Test User") -> dict:
    """Helper to sign up a user and return the JSON response and cookies."""
    res = client.post(
        "/system/signup",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    return res


def login_user(client: TestClient, email: str, password: str) -> dict:
    """Helper to log in a user."""
    return client.post(
        "/system/login",
        json={"email": email, "password": password},
    )


# ============================================================================
# 1. Authentication & Security Tests
# ============================================================================

def test_signup_success(client):
    res = signup_user(client, "alice@example.com", "SecurePass123!", "Alice Smith")
    assert res.status_code == 201
    data = res.json()
    assert data["email"] == "alice@example.com"
    assert data["full_name"] == "Alice Smith"
    assert "id" in data
    # Verify session cookie was set
    assert "zorva_session" in client.cookies
    assert "zorva_csrf" in client.cookies


def test_signup_password_mismatch(client):
    res = client.post(
        "/system/signup",
        json={
            "full_name": "Bob",
            "email": "bob@example.com",
            "password": "Password123!",
            "confirm_password": "DifferentPassword123!",
        },
    )
    assert res.status_code == 422


def test_signup_password_too_short(client):
    res = client.post(
        "/system/signup",
        json={
            "full_name": "Short",
            "email": "short@example.com",
            "password": "short",
            "confirm_password": "short",
        },
    )
    assert res.status_code == 422


def test_signup_duplicate_email_case_insensitive(client):
    signup_user(client, "alice@example.com", "Password123!")
    # Attempt signup with uppercase variant of the same email
    res2 = client.post(
        "/system/signup",
        json={
            "full_name": "Alice Upper",
            "email": "ALICE@EXAMPLE.COM",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert res2.status_code == 400
    assert "already exists" in res2.json()["detail"].lower()


def test_login_success(client):
    signup_user(client, "user@example.com", "ValidPass123!")
    client.cookies.clear()

    res = login_user(client, "user@example.com", "ValidPass123!")
    assert res.status_code == 200
    data = res.json()
    assert data["is_signed_in"] is True
    assert data["user"]["email"] == "user@example.com"
    assert "zorva_session" in client.cookies


def test_login_invalid_password_generic_error(client):
    signup_user(client, "user@example.com", "CorrectPass123!")
    client.cookies.clear()

    res = login_user(client, "user@example.com", "WrongPass123!")
    assert res.status_code == 401
    # Generic error message must not leak whether the email exists
    assert res.json()["detail"] == "Invalid email or password."


def test_login_nonexistent_email_generic_error(client):
    res = login_user(client, "nonexistent@example.com", "SomePass123!")
    assert res.status_code == 401
    # Same generic error message as wrong password
    assert res.json()["detail"] == "Invalid email or password."


def test_login_rate_limiting(client):
    signup_user(client, "target@example.com", "CorrectPass123!")
    client.cookies.clear()

    # 5 failed attempts
    for _ in range(5):
        res = login_user(client, "target@example.com", "WrongPass!")
        assert res.status_code == 401

    # 6th attempt should be blocked with 429
    res_blocked = login_user(client, "target@example.com", "WrongPass!")
    assert res_blocked.status_code == 429
    assert "Too many failed login attempts" in res_blocked.json()["detail"]
    assert "retry-after" in res_blocked.headers


def test_logout_invalidates_session(client):
    signup_user(client, "logout_test@example.com", "SecurePass123!")
    raw_token = client.cookies.get("zorva_session")
    assert raw_token is not None

    # Verify session is in DB
    token_hash = hash_session_token(raw_token)
    assert db.get_session(token_hash) is not None

    # Call logout
    logout_res = client.post("/system/logout")
    assert logout_res.status_code == 200
    assert logout_res.json()["is_signed_in"] is False

    # Verify session deleted from DB
    assert db.get_session(token_hash) is None


def test_expired_session_rejected(client):
    signup_user(client, "expired_test@example.com", "SecurePass123!")
    raw_token = client.cookies.get("zorva_session")
    token_hash = hash_session_token(raw_token)

    # Artificially expire the session in DB
    conn = db._get_connection()
    try:
        with conn:
            past_time = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
            conn.execute("UPDATE user_sessions SET expires_at = ? WHERE token_hash = ?", (past_time, token_hash))
    finally:
        conn.close()

    # Attempt auth-status check
    status_res = client.get("/system/auth-status")
    assert status_res.status_code == 200
    assert status_res.json()["is_signed_in"] is False


# ============================================================================
# 2. Meeting Ownership & Cross-User Isolation Tests
# ============================================================================

def test_meeting_ownership_isolation(client):
    """User A and User B can only see their own meetings in list_meetings."""
    client_a = TestClient(app)
    client_b = TestClient(app)

    signup_user(client_a, "user_a@example.com", "PassForUserA123!")
    signup_user(client_b, "user_b@example.com", "PassForUserB123!")

    # User A creates a meeting
    res_a = client_a.post("/meetings", json={"meet_url": "https://meet.google.com/aaa-user-aaa"})
    assert res_a.status_code == 201
    meeting_a_id = res_a.json()["id"]

    # User B creates a meeting
    res_b = client_b.post("/meetings", json={"meet_url": "https://meet.google.com/bbb-user-bbb"})
    assert res_b.status_code == 201
    meeting_b_id = res_b.json()["id"]

    # User A lists meetings
    list_a = client_a.get("/meetings").json()
    ids_a = [m["id"] for m in list_a]
    assert meeting_a_id in ids_a
    assert meeting_b_id not in ids_a  # User B's meeting must NOT appear

    # User B lists meetings
    list_b = client_b.get("/meetings").json()
    ids_b = [m["id"] for m in list_b]
    assert meeting_b_id in ids_b
    assert meeting_a_id not in ids_b  # User A's meeting must NOT appear


def test_cross_user_access_denial_returns_404(client):
    """Attempting to access another user's meeting must return 404 (not 403) to prevent ID enumeration."""
    client_a = TestClient(app)
    client_b = TestClient(app)

    signup_user(client_a, "alice@example.com", "PassAlice123!")
    signup_user(client_b, "bob@example.com", "PassBob12345!")

    # Alice creates a meeting
    res_a = client_a.post("/meetings", json={"meet_url": "https://meet.google.com/ali-ceee-mtg"})
    meeting_a_id = res_a.json()["id"]

    # Bob attempts to access Alice's meeting across all endpoints
    assert client_b.get(f"/meetings/{meeting_a_id}").status_code == 404
    assert client_b.get(f"/meetings/{meeting_a_id}/status").status_code == 404
    assert client_b.get(f"/meetings/{meeting_a_id}/audio").status_code == 404
    assert client_b.get(f"/meetings/{meeting_a_id}/transcript").status_code == 404
    assert client_b.get(f"/meetings/{meeting_a_id}/notes").status_code == 404
    assert client_b.get(f"/meetings/{meeting_a_id}/summary").status_code == 404
    assert client_b.get(f"/meetings/{meeting_a_id}/export?format=markdown").status_code == 404
    assert client_b.post(f"/meetings/{meeting_a_id}/start").status_code == 404
    assert client_b.post(f"/meetings/{meeting_a_id}/stop").status_code == 404
    assert client_b.post(f"/meetings/{meeting_a_id}/reprocess").status_code == 404


def test_legacy_meetings_isolated_from_new_users(client):
    """Legacy meetings (tagged with 'default_user') must never be visible to new registered users."""
    # Seed 3 legacy meetings under 'default_user'
    db.create_meeting("https://meet.google.com/leg-acy1-aaa", user_id="default_user")
    db.create_meeting("https://meet.google.com/leg-acy2-bbb", user_id="default_user")
    db.create_meeting("https://meet.google.com/leg-acy3-ccc", user_id="default_user")

    # Register a new regular user
    client_new = TestClient(app)
    signup_user(client_new, "new_user@example.com", "NewUserPass123!")

    # New user lists meetings
    meetings_list = client_new.get("/meetings").json()
    assert len(meetings_list) == 0  # Sees 0 meetings, none of the legacy meetings!

    # Create 1 meeting as new user
    client_new.post("/meetings", json={"meet_url": "https://meet.google.com/new-user-mtg"})
    updated_list = client_new.get("/meetings").json()
    assert len(updated_list) == 1
    assert updated_list[0]["meet_url"] == "https://meet.google.com/new-user-mtg"


def test_unauthenticated_request_rejected():
    """Unauthenticated request with auth enforcement header receives 401."""
    client = TestClient(app)
    res = client.get("/meetings", headers={"x-enforce-auth": "true"})
    assert res.status_code == 401
    assert "Authentication required" in res.json()["detail"]

