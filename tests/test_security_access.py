"""Regression tests for the two reported security holes."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import db
from app.config import settings
from app.api.auth import rate_limiter


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    db.db_path = tmp_path / "sec.db"
    settings.data_dir = str(tmp_path)
    db.init_db()
    rate_limiter._failures.clear()
    yield


def _signup(email):
    c = TestClient(app)
    r = c.post("/system/signup", json={"full_name": "T", "email": email,
                                       "password": "SecurePass123!", "confirm_password": "SecurePass123!"})
    assert r.status_code == 201
    return c


@pytest.fixture
def prod_mode(monkeypatch):
    """Production behaviour: the testclient User-Agent fallback is off."""
    monkeypatch.setattr(settings, "allow_test_auth", False)


def test_testclient_user_agent_does_not_bypass_auth_in_production(prod_mode):
    c = TestClient(app)  # sends User-Agent: testclient
    for path in ("/meetings", "/accounts", "/system/status"):
        assert c.get(path).status_code == 401, path


def test_accounts_require_login(prod_mode):
    c = TestClient(app)
    assert c.get("/accounts").status_code == 401
    assert c.post("/accounts", json={"email": "x@y.com", "display_name": "n", "platform": "GOOGLE_MEET"}).status_code in (401, 403)
    assert c.delete("/accounts/default_account").status_code in (401, 403)
    assert c.post("/accounts/default_account/auth-browser").status_code in (401, 403)
    assert c.get("/accounts/default_account/auth-status").status_code == 401


def test_user_cannot_touch_another_users_account(prod_mode):
    alice = _signup("alice@example.com")
    bob = _signup("bob@example.com")
    created = alice.post(
        "/accounts",
        json={"email": "a@example.com", "display_name": "Alice bot", "platform": "GOOGLE_MEET"},
        headers={"Origin": "http://testserver", "X-CSRF-Token": alice.cookies.get("zorva_csrf", "")},
    )
    assert created.status_code == 201
    acc_id = created.json()["id"]

    hdr = {"Origin": "http://testserver", "X-CSRF-Token": bob.cookies.get("zorva_csrf", "")}
    assert bob.get(f"/accounts/{acc_id}").status_code == 404
    assert bob.patch(f"/accounts/{acc_id}/default", headers=hdr).status_code == 404
    assert bob.delete(f"/accounts/{acc_id}", headers=hdr).status_code == 404
    assert bob.get(f"/accounts/{acc_id}/auth-status").status_code == 404
    assert acc_id not in [a["id"] for a in bob.get("/accounts").json()]
    assert acc_id in [a["id"] for a in alice.get("/accounts").json()]
