"""Tests for Meeting Accounts REST API endpoints."""
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import db
from app.config import settings


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    temp_db_path = tmp_path / "test_accounts_api.db"
    db.db_path = temp_db_path
    settings.data_dir = str(tmp_path)
    db.init_db()
    yield


@pytest.fixture
def client():
    return TestClient(app)


def test_list_accounts_api(client):
    res = client.get("/accounts")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert data[0]["is_default"] is True


def test_create_and_manage_account_lifecycle(client):
    # 1. Create account
    payload = {
        "email": "secondary@example.com",
        "display_name": "Secondary Assistant",
        "platform": "GOOGLE_MEET",
        "is_default": False,
    }
    create_res = client.post("/accounts", json=payload)
    assert create_res.status_code == 201
    acc = create_res.json()
    acc_id = acc["id"]
    assert acc["email"] == payload["email"]
    assert acc["display_name"] == payload["display_name"]

    # 2. Get account
    get_res = client.get(f"/accounts/{acc_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == acc_id

    # 3. Set default
    patch_res = client.patch(f"/accounts/{acc_id}/default")
    assert patch_res.status_code == 200
    assert patch_res.json()["is_default"] is True

    # 4. Delete account
    del_res = client.delete(f"/accounts/{acc_id}")
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "ok"

    # 5. Confirm deleted
    assert client.get(f"/accounts/{acc_id}").status_code == 404
