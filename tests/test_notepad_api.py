"""Tests for the notepad backend: migrations, scratch notes, autosave, search, trash, folders, templates, AI."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import notepad_llm
from app.main import app
from app.database import db
from app.config import settings
from app.api.auth import rate_limiter


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    db.db_path = tmp_path / "np.db"
    settings.data_dir = str(tmp_path)
    (tmp_path / "meetings").mkdir(parents=True, exist_ok=True)
    db.init_db()
    rate_limiter._failures.clear()
    yield


def _client(email):
    c = TestClient(app)
    r = c.post("/system/signup", json={"full_name": "T", "email": email,
                                       "password": "SecurePass123!", "confirm_password": "SecurePass123!"})
    assert r.status_code == 201
    return c


@pytest.fixture
def a():
    return _client("a@example.com")


@pytest.fixture
def b():
    return _client("b@example.com")


def scratch(c, **body):
    r = c.post("/meetings", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_migration_idempotent_and_adds_columns(tmp_path):
    p = tmp_path / "old.db"
    conn = sqlite3.connect(p)
    conn.execute("CREATE TABLE meetings (id TEXT PRIMARY KEY, meet_url TEXT NOT NULL, status TEXT NOT NULL, "
                 "created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO meetings VALUES ('x','u','IDLE','2024-01-01')")
    conn.commit(); conn.close()
    db.db_path = p
    db.init_db(); db.init_db()
    conn = sqlite3.connect(p)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(meetings)")}
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert {"my_notes", "title", "template_id", "deleted_at"} <= cols
    assert {"folders", "folder_notes", "user_templates"} <= tables
    m = db.get_meeting("x")
    assert m.my_notes == "" and m.deleted_at is None


def test_scratch_note_and_existing_url_behaviour(a):
    for body in (None, {}, {"title": "Idea"}):
        r = a.post("/meetings", json=body) if body is not None else a.post("/meetings")
        assert r.status_code == 201
        d = r.json()
        assert d["platform"] == "UNKNOWN" and d["status"] == "IDLE" and d["meet_url"] == ""
    assert scratch(a, title="Idea")["title"] == "Idea"
    real = scratch(a, meet_url="https://meet.google.com/abc-defg-hij")
    assert real["platform"] == "GOOGLE_MEET"
    bad = a.post("/meetings", json={"meet_url": "not a url"})
    assert bad.status_code == 422


def test_start_scratch_note_is_400(a):
    m = scratch(a)
    r = a.post(f"/meetings/{m['id']}/start")
    assert r.status_code == 400 and "scratch" in r.json()["detail"].lower()


def test_patch_autosave(a):
    m = scratch(a)
    r = a.patch(f"/meetings/{m['id']}", json={"my_notes": "hello", "title": "T1"})
    assert r.status_code == 200 and r.json()["my_notes"] == "hello" and r.json()["title"] == "T1"
    r = a.patch(f"/meetings/{m['id']}", json={"my_notes": "hello 2"})
    assert r.json()["title"] == "T1" and r.json()["my_notes"] == "hello 2"
    assert a.get(f"/meetings/{m['id']}").json()["my_notes"] == "hello 2"
    assert a.patch("/meetings/nope", json={"title": "x"}).status_code == 404


def test_search_and_escape(a):
    m1 = scratch(a, title="Budget review")
    m2 = scratch(a, title="Other")
    a.patch(f"/meetings/{m2['id']}", json={"my_notes": "discuss 100% growth"})
    ids = lambda q: {x["id"] for x in a.get("/meetings", params={"q": q}).json()}
    assert ids("budget") == {m1["id"]}
    assert ids("growth") == {m2["id"]}
    assert ids("100%") == {m2["id"]}
    assert ids("zzz") == set()
    # transcript text is searched too
    tdir = settings.meetings_dir / m1["id"] / "transcript"
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "transcript.txt").write_text("[00:01] we talked about pelicans", encoding="utf-8")
    assert ids("pelicans") == {m1["id"]}


def test_trash_restore_permanent(a):
    m = scratch(a)
    mid = m["id"]
    assert a.delete(f"/meetings/{mid}", params={"permanent": "true"}).status_code == 400
    assert a.delete(f"/meetings/{mid}").json() == {"ok": True}
    assert mid not in {x["id"] for x in a.get("/meetings").json()}
    trashed = a.get("/meetings", params={"trashed": "true"}).json()
    assert [x["id"] for x in trashed] == [mid] and trashed[0]["deleted_at"]
    r = a.post(f"/meetings/{mid}/restore")
    assert r.status_code == 200 and r.json()["deleted_at"] is None
    a.delete(f"/meetings/{mid}")
    assert a.delete(f"/meetings/{mid}", params={"permanent": "true"}).json() == {"ok": True}
    assert a.get(f"/meetings/{mid}").status_code == 404


def test_folders_many_to_many(a):
    n1, n2 = scratch(a), scratch(a)
    f1 = a.post("/folders", json={"name": "Work"}).json()
    f2 = a.post("/folders", json={"name": "Ideas"}).json()
    for f in (f1, f2):
        assert a.put(f"/folders/{f['id']}/notes/{n1['id']}").json() == {"ok": True}
    assert a.put(f"/folders/{f1['id']}/notes/{n1['id']}").status_code == 200  # idempotent
    a.put(f"/folders/{f1['id']}/notes/{n2['id']}")
    counts = {f["name"]: f["note_count"] for f in a.get("/folders").json()}
    assert counts == {"Work": 2, "Ideas": 1}
    in_f1 = {x["id"] for x in a.get("/meetings", params={"folder_id": f1["id"]}).json()}
    assert in_f1 == {n1["id"], n2["id"]}
    assert a.patch(f"/folders/{f1['id']}", json={"name": "Jobs"}).json()["name"] == "Jobs"
    assert a.delete(f"/folders/{f1['id']}/notes/{n2['id']}").status_code == 200
    assert a.delete(f"/folders/{f2['id']}").status_code == 200
    assert a.get(f"/meetings/{n1['id']}").status_code == 200  # notes stay
    assert a.get("/meetings", params={"folder_id": f2["id"]}).status_code == 404


def test_templates(a):
    ts = a.get("/templates").json()
    ids = {t["id"] for t in ts}
    assert {"general", "one-on-one", "standup", "interview", "sales-call", "customer-discovery"} <= ids
    assert all(t["sections"] for t in ts)
    assert a.delete("/templates/general").status_code == 400
    r = a.post("/templates", json={"name": "Mine", "description": "d",
                                   "sections": [{"title": "S", "prompt": "p"}]})
    assert r.status_code == 201
    t = r.json()
    assert t["sections"] == [{"title": "S", "prompt": "p"}]
    assert t["id"] in {x["id"] for x in a.get("/templates").json()}
    assert a.delete(f"/templates/{t['id']}").json() == {"ok": True}
    assert a.delete(f"/templates/{t['id']}").status_code == 404
    assert a.post("/templates", json={"name": "x", "sections": []}).status_code == 422


def _seed_transcript(mid):
    d = settings.meetings_dir / mid / "transcript"
    d.mkdir(parents=True, exist_ok=True)
    (d / "transcript.txt").write_text("[00:01] We agreed to launch the pricing page on Friday\n", encoding="utf-8")
    (d / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 1.5, "end": 4, "text": "We agreed to launch the pricing page on Friday"}]}), encoding="utf-8")


def test_enhance_lines_chat_with_mock(a, monkeypatch):
    m = scratch(a)
    mid = m["id"]
    _seed_transcript(mid)
    a.patch(f"/meetings/{mid}", json={"my_notes": "launch pricing page"})
    seen = {}

    def fake(prompt):
        seen["p"] = prompt
        if "Return ONLY JSON: {\"lines\"" in prompt:
            return json.dumps({"lines": [
                {"text": "Launch the pricing page on Friday", "section": "Decisions", "from_user_note": True},
                {"text": "Unrelated filler", "section": "Decisions", "from_user_note": False}]})
        return json.dumps({"answer": "Friday.", "citations": [{"quote": "launch the pricing page on Friday"}]})

    monkeypatch.setattr(notepad_llm, "call_llm", fake)
    r = a.post(f"/meetings/{mid}/enhance", json={"template_id": "general"})
    assert r.status_code == 200 and r.json()["template_id"] == "general"
    assert "launch pricing page" in seen["p"] and "Decisions" in seen["p"]
    lines = a.get(f"/meetings/{mid}/lines").json()["lines"]
    assert lines[0]["from_user_note"] is True and lines[0]["quotes"][0]["start_ms"] == 1500
    assert lines[1]["quotes"] == []
    assert "Friday" in a.get(f"/meetings/{mid}/notes").json()["notes"]
    c = a.post(f"/meetings/{mid}/chat", json={"question": "When?"}).json()
    assert c["answer"] == "Friday." and c["citations"][0]["start_ms"] == 1500
    g = a.post("/chat", json={"question": "pricing page launch"})
    assert g.status_code == 200
    assert a.post(f"/meetings/{mid}/enhance", json={"template_id": "nope"}).status_code == 404


def test_lines_fallback_without_llm(a):
    m = scratch(a)
    mid = m["id"]
    _seed_transcript(mid)
    d = settings.meetings_dir / mid / "notes"
    d.mkdir(parents=True, exist_ok=True)
    (d / "notes.md").write_text("## Topics\n- Launch the pricing page Friday\n- Nothing matching xyzzy\n", encoding="utf-8")
    lines = a.get(f"/meetings/{mid}/lines").json()["lines"]
    assert len(lines) == 2
    assert lines[0]["quotes"] and lines[1]["quotes"] == []


def test_llm_unavailable_returns_503(a, monkeypatch):
    m = scratch(a)
    a.patch(f"/meetings/{m['id']}", json={"my_notes": "some notes about pricing"})
    monkeypatch.setattr(notepad_llm.ollama_service, "api_key", "")
    r = a.post(f"/meetings/{m['id']}/enhance", json={})
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["detail"]
    assert a.post(f"/meetings/{m['id']}/chat", json={"question": "q"}).status_code == 503
    assert a.post("/chat", json={"question": "pricing notes"}).status_code == 503
    empty = scratch(a)
    assert a.post(f"/meetings/{empty['id']}/enhance", json={}).status_code == 400


def test_cross_user_isolation(a, b, monkeypatch):
    monkeypatch.setattr(notepad_llm, "call_llm", lambda p: json.dumps({"answer": "x", "citations": [
        {"meeting_id": "zzz", "quote": "q"}]}))
    m = scratch(a, title="secret")
    a.patch(f"/meetings/{m['id']}", json={"my_notes": "classified pricing"})
    f = a.post("/folders", json={"name": "A folder"}).json()
    t = a.post("/templates", json={"name": "T", "sections": [{"title": "s"}]}).json()
    mid, fid = m["id"], f["id"]
    assert b.get(f"/meetings/{mid}").status_code == 404
    assert b.patch(f"/meetings/{mid}", json={"title": "x"}).status_code == 404
    assert b.post(f"/meetings/{mid}/enhance", json={}).status_code == 404
    assert b.get(f"/meetings/{mid}/lines").status_code == 404
    assert b.post(f"/meetings/{mid}/chat", json={"question": "q"}).status_code == 404
    assert b.delete(f"/meetings/{mid}").status_code == 404
    assert b.post(f"/meetings/{mid}/restore").status_code == 404
    assert b.get("/meetings", params={"q": "classified"}).json() == []
    assert b.get("/folders").json() == []
    assert b.patch(f"/folders/{fid}", json={"name": "x"}).status_code == 404
    assert b.delete(f"/folders/{fid}").status_code == 404
    assert b.put(f"/folders/{fid}/notes/{mid}").status_code == 404
    mb = scratch(b)
    assert b.put(f"/folders/{fid}/notes/{mb['id']}").status_code == 404
    assert a.put(f"/folders/{fid}/notes/{mb['id']}").status_code == 404
    assert b.get("/meetings", params={"folder_id": fid}).status_code == 404
    assert b.post("/chat", json={"question": "classified", "folder_id": fid}).status_code == 404
    assert t["id"] not in {x["id"] for x in b.get("/templates").json()}
    assert b.delete(f"/templates/{t['id']}").status_code == 404
    # global chat never leaks A's notes or accepts foreign citation ids
    r = b.post("/chat", json={"question": "classified pricing"})
    assert r.status_code == 200 and r.json()["citations"] == []
    assert a.get(f"/meetings/{mid}").json()["title"] == "secret"
