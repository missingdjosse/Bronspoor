import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from conftest import FakeTranscriber, upload_ready, wait_for_analysis
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import ClaimSpan, Suggestion


def test_atomic_queue_serializes_records_and_completes_empty_runs(client, monkeypatch):
    entered, release = Event(), Event()
    calls = []

    async def slow_provider(settings, segments):
        calls.append(segments[0]["id"])
        entered.set()
        if not await asyncio.to_thread(release.wait, 5):
            raise RuntimeError("Test did not release analysis")
        return "heuristic", []

    monkeypatch.setattr("app.analysis.suggest", slow_provider)
    try:
        first = upload_ready(client)
        assert entered.wait(timeout=2)
        second = upload_ready(client)
        assert second["analysis_status"] == "queued"

        def request(item):
            return client.post(f"/api/recordings/{item['id']}/suggest").json()["analysis_status"]

        with ThreadPoolExecutor(max_workers=4) as requests:
            states = list(requests.map(request, (first, second, first, second)))
        assert states == ["running", "queued", "running", "queued"]
        assert calls == [first["segments"][0]["id"]]
    finally:
        release.set()
    for item in (first, second):
        assert wait_for_analysis(client, item["id"])["claims"] == []
        assert request(item) == "completed"
    assert calls == [first["segments"][0]["id"], second["segments"][0]["id"]]


def test_journalist_can_mark_and_edit_status_and_notes_during_analysis(client, monkeypatch):
    release = Event()

    async def slow_provider(settings, segments):
        if not await asyncio.to_thread(release.wait, 5):
            raise RuntimeError("Test did not release analysis")
        segment = segments[1]
        return "ollama", [
            Suggestion(
                spans=[
                    ClaimSpan(
                        segment_id=segment["id"],
                        start_char=0,
                        end_char=len(segment["text"]),
                        quote=segment["text"],
                    )
                ],
                statement="Afzonderlijk voorstel",
                reason="Controleer de oorspronkelijke bron.",
                query="oorspronkelijke bron",
            )
        ]

    monkeypatch.setattr("app.analysis.suggest", slow_provider)
    try:
        recording = upload_ready(client)
        segment = recording["segments"][0]
        response = client.post(
            f"/api/recordings/{recording['id']}/claims",
            json={
                "segment_id": segment["id"],
                "start_char": 0,
                "end_char": len(segment["text"]),
                "quote": segment["text"],
            },
        )
        assert response.status_code == 201
        claim = response.json()["claims"][0]
        assert claim["origin"] == "manual"
        path = f"/api/claims/{claim['id']}"
        content = dict(
            text=claim["text"],
            reason=claim["reason"],
            query="bevolking",
            notes="Controleer de definitie van de bevolking.",
        )
        assert client.patch(path, json=content).status_code == 200
        stored = client.patch(path, json={"status": "reviewed"}).json()
        assert {key: stored[key] for key in content} == content
        assert (
            client.patch(path, json={"status": "reviewed", "notes": "Incomplete payload"}).status_code == 422
        )
        assert client.patch(path, json={"status": "true"}).status_code == 422
        updated = client.patch(path, json={**content, "query": "latere zoekterm"}).json()
        assert updated["status"] == "reviewed"
    finally:
        release.set()
    settled = wait_for_analysis(client, recording["id"])
    assert [item["origin"] for item in settled["claims"]] == ["manual", "ollama"]
    assert settled["claims"][0]["status"] == "reviewed"
    assert settled["claims"][0]["notes"] == content["notes"]
    assert settled["claims"][0]["query"] == "latere zoekterm"


def test_legacy_database_is_preserved_and_migration_is_repeatable(tmp_path, monkeypatch):
    database = tmp_path / "bronspoor.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.executescript("""
          CREATE TABLE recordings (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, file_path TEXT NOT NULL,
            status TEXT NOT NULL, error TEXT, language TEXT, duration REAL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
          );
          CREATE TABLE segments (
            id TEXT PRIMARY KEY, recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
            start REAL NOT NULL, end REAL NOT NULL, text TEXT NOT NULL
          );
          CREATE TABLE claims (
            id TEXT PRIMARY KEY, recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
            segment_id TEXT NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
            start_char INTEGER NOT NULL, end_char INTEGER NOT NULL, quote TEXT NOT NULL,
            text TEXT NOT NULL, reason TEXT NOT NULL, query TEXT NOT NULL, origin TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open', notes TEXT NOT NULL DEFAULT '', claim_type TEXT,
            UNIQUE(segment_id, start_char, end_char, quote)
          );
          CREATE TABLE sources (
            id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
            title TEXT NOT NULL, url TEXT NOT NULL, excerpt TEXT NOT NULL, provider TEXT NOT NULL,
            query TEXT NOT NULL, retrieved_at TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
            provenance TEXT NOT NULL, UNIQUE(claim_id,url)
          );
          INSERT INTO recordings VALUES ('r','test.wav','test.wav','ready',NULL,'nl',4,'2026-11-29');
          INSERT INTO recordings VALUES ('r2','test2.wav','test2.wav','ready',NULL,'nl',4,'2026-11-29');
          INSERT INTO segments VALUES ('p','r',0,4,'Bewaarde passage.');
          INSERT INTO claims VALUES (
            'c','r','p',0,17,'Bewaarde passage.','Bewaarde claim','Reden','zoekterm',
            'ollama','investigating','Claimnotitie','other'
          );
          INSERT INTO sources VALUES (
            's','c','Bron','https://example.org/bron','Samenvatting','Crossref','zoekterm',
            '2026-11-29','Bronnotitie','{}'
          );
        """)
    calls = []

    async def provider(settings, segments):
        calls.append(segments)
        return "heuristic", []

    monkeypatch.setattr("app.analysis.suggest", provider)
    with TestClient(create_app(Settings(data_dir=tmp_path), FakeTranscriber())) as client:
        before = client.get("/api/recordings/r").json()
        assert before["analysis_status"] == "idle"
        assert before["segments"][0]["text"] == "Bewaarde passage."
        claim = before["claims"][0]
        assert claim["spans"] == [
            {"segment_id": "p", "start_char": 0, "end_char": 17, "quote": "Bewaarde passage."}
        ]
        assert claim["segment_id"] == "p" and claim["notes"] == "Claimnotitie"
        assert claim["status"] == "investigating"
        assert claim["sources"][0]["claim_id"] == "c" and claim["sources"][0]["notes"] == "Bronnotitie"
        # Simulate persisted in-flight work without invoking the model.
        client.app.state.db.execute("UPDATE recordings SET analysis_status='queued' WHERE id='r'")
        client.app.state.db.execute("UPDATE recordings SET analysis_status='running' WHERE id='r2'")
    with TestClient(create_app(Settings(data_dir=tmp_path), FakeTranscriber())) as restarted:
        after = restarted.get("/api/recordings/r").json()
        assert after["status"] == "ready" and after["analysis_status"] == "failed"
        assert "herstart" in after["analysis_error"]
        assert restarted.get("/api/recordings/r2").json()["analysis_status"] == "failed"
        assert after["segments"] == before["segments"] and after["claims"] == before["claims"]
        assert calls == []
        assert restarted.post("/api/recordings/r/suggest").status_code == 202
        assert wait_for_analysis(restarted, "r")["claims"] == before["claims"]
        assert len(calls) == 1
