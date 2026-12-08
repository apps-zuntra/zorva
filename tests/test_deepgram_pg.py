from app.transcription.deepgram_service import DeepgramService, Transcriber
from app.config import settings


def test_deepgram_parse_utterances_with_speakers():
    data = {
        "metadata": {"duration": 12.5},
        "results": {
            "channels": [{"detected_language": "en"}],
            "utterances": [
                {"start": 0.0, "end": 3.2, "transcript": "Hello team.", "speaker": 0, "confidence": 0.98},
                {"start": 3.4, "end": 6.0, "transcript": "Let's start.", "speaker": 1, "confidence": 0.95},
            ],
        },
    }
    r = DeepgramService._parse(data)
    assert r["duration"] == 12.5 and r["provider"] == "deepgram"
    assert r["segments"][1]["speaker"] == "Speaker 2"
    assert "[00:00:00] Speaker 1: Hello team." in r["text"]


def test_deepgram_empty_result():
    assert "No speech" in DeepgramService._parse({})["text"]


def test_transcriber_falls_back_to_whisper(monkeypatch, tmp_path):
    t = Transcriber()
    monkeypatch.setattr(settings, "stt_provider", "deepgram")
    t.deepgram.api_key = "k"
    monkeypatch.setattr(t.deepgram, "transcribe", lambda p: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setattr(t.whisper, "transcribe", lambda p, **k: {"text": "local"})
    assert t.transcribe(tmp_path / "a.wav") == {"text": "local"}


def test_pg_connection_translates_sql(monkeypatch):
    from app.database import pg

    seen = []

    class FakeConn:
        def execute(self, sql, params=()):
            seen.append(sql)

    class FakePool:
        def getconn(self):
            return FakeConn()

    monkeypatch.setattr(pg, "_get_pool", lambda dsn: FakePool())
    c = pg.PgConnection("x")
    c.execute("INSERT OR IGNORE INTO folder_notes (a, b) VALUES (?, ?)", (1, 2))
    c.execute("SELECT * FROM meetings WHERE title LIKE '50%' AND id = ?", ("x",))
    assert seen[0] == "INSERT INTO folder_notes (a, b) VALUES (%s, %s) ON CONFLICT DO NOTHING"
    assert seen[1] == "SELECT * FROM meetings WHERE title LIKE '50%%' AND id = %s"
