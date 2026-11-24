"""Tests for Stage 2 Profile Name Editing, Remembered Account Switching, and Display Name Fallback."""
import pytest
from fastapi.testclient import TestClient
from pathlib import Path

from app.main import app
from app.database import db, MeetingPlatform
from app.config import settings
from app.api.auth import hash_password, generate_session_token, hash_session_token, SESSION_DURATION_DAYS
from datetime import datetime, timezone, timedelta


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    """Isolate database to temporary directory during test run."""
    temp_db_path = tmp_path / "test_meetings.db"
    temp_meetings_dir = tmp_path / "meetings"
    temp_meetings_dir.mkdir(parents=True, exist_ok=True)

    db.db_path = temp_db_path
    settings.data_dir = str(tmp_path)
    db.init_db()
    yield


@pytest.fixture
def client():
    return TestClient(app)


def create_test_user_and_session(email: str, full_name: str, password: str = "SecurePass123!"):
    """Helper to create a user and active session in test database."""
    salt, pwd_hash = hash_password(password)
    user = db.create_user(email=email, full_name=full_name, password_hash=pwd_hash, salt=salt)
    raw_token, token_hash = generate_session_token()
    expires_at = (datetime.now(timezone.utc) + timedelta(days=SESSION_DURATION_DAYS)).isoformat()
    db.create_session(token_hash=token_hash, user_id=user.id, expires_at=expires_at)
    return user, raw_token


def test_update_profile_name_success(client):
    """Authenticated user can update full_name successfully."""
    user, token = create_test_user_and_session("alice@example.com", "Alice Original")

    response = client.patch(
        "/system/profile",
        json={"full_name": "Alice Updated"},
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["full_name"] == "Alice Updated"
    assert data["email"] == "alice@example.com"
    assert data["id"] == user.id

    # Verify persistence in database
    db_user = db.get_user(user.id)
    assert db_user.full_name == "Alice Updated"

    # Verify auth-status endpoint returns updated name
    auth_res = client.get("/system/auth-status", cookies={"zorva_session": token})
    assert auth_res.json()["full_name"] == "Alice Updated"


def test_update_profile_name_strips_whitespace(client):
    """Leading and trailing whitespace must be trimmed before saving."""
    user, token = create_test_user_and_session("bob@example.com", "Bob Original")

    response = client.patch(
        "/system/profile",
        json={"full_name": "   Bob Clean Name   "},
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "Bob Clean Name"

    db_user = db.get_user(user.id)
    assert db_user.full_name == "Bob Clean Name"


def test_update_profile_name_rejects_empty_and_whitespace_only(client):
    """Empty or whitespace-only names must be rejected with HTTP 422."""
    user, token = create_test_user_and_session("charlie@example.com", "Charlie Original")

    # Empty string
    res_empty = client.patch(
        "/system/profile",
        json={"full_name": ""},
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert res_empty.status_code == 422

    # Whitespace only
    res_spaces = client.patch(
        "/system/profile",
        json={"full_name": "     "},
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert res_spaces.status_code == 422

    # Verify database unchanged
    db_user = db.get_user(user.id)
    assert db_user.full_name == "Charlie Original"


def test_update_profile_name_rejects_over_100_chars(client):
    """Names exceeding 100 characters must be rejected with HTTP 422."""
    user, token = create_test_user_and_session("david@example.com", "David Original")

    long_name = "A" * 101
    response = client.patch(
        "/system/profile",
        json={"full_name": long_name},
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 422

    db_user = db.get_user(user.id)
    assert db_user.full_name == "David Original"


def test_update_profile_name_unauthenticated(client):
    """Unauthenticated requests must be rejected with HTTP 401."""
    response = client.patch(
        "/system/profile",
        json={"full_name": "Intruder Name"},
        headers={"Origin": "http://testserver", "x-enforce-auth": "true"},
    )
    assert response.status_code == 401


def test_display_name_fallback_for_zoom_and_teams(client):
    """Zoom and Teams meetings inherit updated full_name when display_name is not provided."""
    from app.meet import coordinator

    user, token = create_test_user_and_session("host@example.com", "Dr. Jane Host")

    # 1. Teams meeting without explicit display_name
    teams_payload = {
        "platform": "TEAMS",
        "meet_url": "https://teams.microsoft.com/l/meetup-join/19%3ameeting_test1",
    }
    res_teams = client.post(
        "/meetings",
        json=teams_payload,
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert res_teams.status_code == 201
    teams_meeting_id = res_teams.json()["id"]
    assert coordinator._join_params.get(teams_meeting_id, {}).get("display_name") == "Dr. Jane Host"

    # 2. Zoom meeting with default placeholder "AI Meeting Bot"
    zoom_payload = {
        "platform": "ZOOM",
        "meet_url": "https://zoom.us/j/1234567890",
        "display_name": "AI Meeting Bot",
    }
    res_zoom = client.post(
        "/meetings",
        json=zoom_payload,
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert res_zoom.status_code == 201
    zoom_meeting_id = res_zoom.json()["id"]
    assert coordinator._join_params.get(zoom_meeting_id, {}).get("display_name") == "Dr. Jane Host"

    # 3. Zoom meeting with explicit custom display_name (must NOT be overridden)
    custom_payload = {
        "platform": "ZOOM",
        "meet_url": "https://zoom.us/j/9876543210",
        "display_name": "Custom Attendee",
    }
    res_custom = client.post(
        "/meetings",
        json=custom_payload,
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert res_custom.status_code == 201
    custom_meeting_id = res_custom.json()["id"]
    assert coordinator._join_params.get(custom_meeting_id, {}).get("display_name") == "Custom Attendee"


def test_google_meet_identity_not_overridden(client):
    """Google Meet must not register Zorva full_name as a display_name override."""
    from app.meet import coordinator

    user, token = create_test_user_and_session("meet_user@example.com", "Meet Host")

    payload = {
        "platform": "GOOGLE_MEET",
        "meet_url": "https://meet.google.com/xyz-uvwx-rst",
    }
    res = client.post(
        "/meetings",
        json=payload,
        cookies={"zorva_session": token},
        headers={"Origin": "http://testserver"},
    )
    assert res.status_code == 201
    meet_id = res.json()["id"]
    # For Google Meet without custom display name, coordinator params must be empty or None
    assert coordinator._join_params.get(meet_id, {}).get("display_name") is None


def test_account_switch_session_lifecycle(client):
    """Switching accounts preserves Account A on failure and cleanly replaces session on success."""
    # Create Account A and Account B
    user_a, token_a = create_test_user_and_session("account_a@example.com", "User Alpha", "PasswordA123!")
    user_b, token_b_initial = create_test_user_and_session("account_b@example.com", "User Beta", "PasswordB123!")

    # Verify Account A is active
    res_auth_a = client.get("/system/auth-status", cookies={"zorva_session": token_a})
    assert res_auth_a.json()["id"] == user_a.id

    # 1. Attempt switch to Account B with WRONG password
    res_fail = client.post(
        "/system/login",
        json={"email": "account_b@example.com", "password": "WrongPassword999!"},
        cookies={"zorva_session": token_a},
        headers={"Origin": "http://testserver"},
    )
    assert res_fail.status_code == 401

    # Verify Account A's session remains active and valid
    res_still_a = client.get("/system/auth-status", cookies={"zorva_session": token_a})
    assert res_still_a.json()["id"] == user_a.id

    # 2. Attempt switch to Account B with CORRECT password
    res_success = client.post(
        "/system/login",
        json={"email": "account_b@example.com", "password": "PasswordB123!"},
        cookies={"zorva_session": token_a},
        headers={"Origin": "http://testserver"},
    )
    assert res_success.status_code == 200
    new_cookies = res_success.cookies
    token_b_new = new_cookies.get("zorva_session")
    assert token_b_new is not None
    assert token_b_new != token_a

    # Verify Account A's old session was deleted from database
    token_a_hash = hash_session_token(token_a)
    assert db.get_session(token_a_hash) is None

    # Verify client is now authenticated as Account B
    res_now_b = client.get("/system/auth-status", cookies={"zorva_session": token_b_new})
    assert res_now_b.json()["id"] == user_b.id
    assert res_now_b.json()["email"] == "account_b@example.com"

