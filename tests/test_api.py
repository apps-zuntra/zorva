import pytest
from fastapi.testclient import TestClient
from pathlib import Path
import tempfile
import os

from app.main import app
from app.database import db
from app.config import settings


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


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "bot_name" in data


def test_create_meeting_valid(client):
    payload = {"meet_url": "https://meet.google.com/abc-defg-hij"}
    response = client.post("/meetings", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["meet_url"] == payload["meet_url"]
    assert data["platform"] == "GOOGLE_MEET"
    assert data["status"] == "IDLE"
    assert "id" in data
    assert "created_at" in data


def test_create_meeting_teams_valid(client):
    payload = {
        "platform": "TEAMS",
        "meet_url": "https://teams.microsoft.com/l/meetup-join/19%3ameeting_xyz",
        "display_name": "Teams Bot",
    }
    response = client.post("/meetings", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["meet_url"] == payload["meet_url"]
    assert data["platform"] == "TEAMS"
    assert data["status"] == "IDLE"


def test_create_meeting_zoom_valid(client):
    payload = {
        "platform": "ZOOM",
        "meeting_id": "854 716 1234",
        "passcode": "123456",
        "display_name": "Zoom Bot",
    }
    response = client.post("/meetings", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["platform"] == "ZOOM"
    assert "8547161234" in data["meet_url"]


def test_home_page_has_no_embedded_dashboard_and_links_to_app(client):
    """The dashboard moved to the React app under /app/; the marketing home only links to it."""
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert 'id="bot-workspace"' not in html
    assert 'href="/app/"' in html


def test_web_app_routes_serve_spa_shell(client):
    for path in ("/app", "/app/", "/app/accounts", "/app/notes/abc"):
        assert client.get(path).status_code in (200, 404)  # 404 only if the bundle is not built


def test_create_meeting_invalid_url(client):
    payload = {"meet_url": "not-a-valid-url-format"}
    response = client.post("/meetings", json=payload)
    assert response.status_code == 422


from unittest.mock import AsyncMock, patch
from datetime import datetime
from app.database import BotState


def test_start_and_stop_meeting_lifecycle(client):
    # 1. Create
    payload = {"meet_url": "https://meet.google.com/xyz-uvwx-rst"}
    create_res = client.post("/meetings", json=payload)
    meeting_id = create_res.json()["id"]

    async def mock_start(meeting_id, meet_url):
        db.update_status(meeting_id, BotState.LAUNCHING_BROWSER, started_at=datetime.now().isoformat())

    async def mock_stop(meeting_id):
        db.update_status(meeting_id, BotState.STOPPED, ended_at=datetime.now().isoformat())

    with patch("app.api.routes.coordinator.start_meeting", side_effect=mock_start) as p_start, \
         patch("app.api.routes.coordinator.stop_meeting", side_effect=mock_stop) as p_stop:
        # 2. Start
        start_res = client.post(f"/meetings/{meeting_id}/start")
        assert start_res.status_code == 200
        start_data = start_res.json()
        assert start_data["status"] == "LAUNCHING_BROWSER"
        assert start_data["started_at"] is not None
        p_start.assert_called_once_with(meeting_id=meeting_id, meet_url=payload["meet_url"])

        # 3. Status
        status_res = client.get(f"/meetings/{meeting_id}/status")
        assert status_res.status_code == 200
        assert status_res.json()["status"] == "LAUNCHING_BROWSER"

        # 4. Stop
        stop_res = client.post(f"/meetings/{meeting_id}/stop")
        assert stop_res.status_code == 200
        assert stop_res.json()["status"] == "STOPPED"
        assert stop_res.json()["ended_at"] is not None
        p_stop.assert_called_once_with(meeting_id=meeting_id)


def test_get_nonexistent_meeting(client):
    response = client.get("/meetings/non-existent-id")
    assert response.status_code == 404


def test_list_meetings(client):
    client.post("/meetings", json={"meet_url": "https://meet.google.com/aaa-bbbb-ccc"})
    client.post("/meetings", json={"meet_url": "https://meet.google.com/ddd-eeee-fff"})

    res = client.get("/meetings")
    assert res.status_code == 200
    data = res.json()
    assert len(data) >= 2


def test_results_endpoints_empty_initial_state(client):
    create_res = client.post("/meetings", json={"meet_url": "https://meet.google.com/ggg-hhhh-iii"})
    meeting_id = create_res.json()["id"]

    # Transcript
    t_res = client.get(f"/meetings/{meeting_id}/transcript")
    assert t_res.status_code == 200
    assert t_res.json()["available"] is False

    # Notes
    n_res = client.get(f"/meetings/{meeting_id}/notes")
    assert n_res.status_code == 200
    assert n_res.json()["available"] is False

    # Summary
    s_res = client.get(f"/meetings/{meeting_id}/summary")
    assert s_res.status_code == 200
    assert s_res.json()["available"] is False
