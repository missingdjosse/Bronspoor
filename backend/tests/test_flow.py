import json
import time

from conftest import FakeTranscriber, upload_ready
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Suggestion


def test_normalized_ai_claim_keeps_citation_type_and_deduplicates(client, monkeypatch):
    recording = upload_ready(client)
    first, second = recording["segments"]
    path = f"/api/recordings/{recording['id']}/suggest"

    async def select_passages(settings, segments):
        return "ollama", [
            Suggestion(
                segment_id=segment["id"],
                quote=segment["text"],
                reason="Controleer de telling.",
                query="bevolkingsgroei telling",
                statement=statement,
                claim_type="statistical",
            )
            for segment, statement in [
                (first, "De bevolking groeide met 20 procent."),
                (second, "de bevolking groeide met 20 procent!"),
            ]
        ]

    monkeypatch.setattr("app.main.suggest", select_passages)
    result = client.post(path).json()
    assert result["added"] == 1
    claim = result["recording"]["claims"][0]
    assert claim["text"] == "De bevolking groeide met 20 procent."
    assert claim["quote"] == first["text"] and claim["claim_type"] == "statistical"
    assert client.post(path).json()["added"] == 0


def test_complete_editorial_flow_and_persistence(client, tmp_path):
    recording = upload_ready(client)
    recording_id = recording["id"]
    assert "file_path" not in recording
    assert recording["segments"][0]["end"] == 4.2
    assert client.get(f"/api/recordings/{recording_id}/audio").content == b"test boundary audio"
    suggestions = client.post(f"/api/recordings/{recording_id}/suggest").json()
    assert suggestions["provider"] == "heuristic"
    claims = suggestions["recording"]["claims"]
    assert len(claims) == 1
    claim = claims[0]
    assert claim["origin"] == "heuristic" and claim["status"] == "open"
    # Repeated suggestions are idempotent and preserve journalist edits.
    body = {
        "text": "Groei van de bevolking",
        "reason": "Referentiejaar en meetgebied ontbreken.",
        "query": "population growth",
        "status": "investigating",
        "notes": "Vraag cijfers aan de spreker.",
    }
    assert client.patch(f"/api/claims/{claim['id']}", json=body).status_code == 200
    repeated = client.post(f"/api/recordings/{recording_id}/suggest").json()["recording"]["claims"]
    assert len(repeated) == 1 and repeated[0]["text"] == body["text"]
    # Real user links are accepted as explicitly manual, not verified search output.
    source_body = {
        "title": "Eigen onderzoeksbron",
        "url": "https://example.org/research",
        "excerpt": "Zelf ingevoerde beschrijving",
        "notes": "Nog lezen",
    }
    source_response = client.post(f"/api/claims/{claim['id']}/sources", json=source_body)
    assert source_response.status_code == 201
    source = source_response.json()
    assert source["provider"] == "Handmatig"
    assert client.post(f"/api/claims/{claim['id']}/sources", json=source_body).status_code == 409
    assert (
        client.patch(f"/api/sources/{source['id']}", json={**source_body, "notes": "Gelezen"}).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/segments/{recording['segments'][0]['id']}", json={"text": "Gecorrigeerde tekst."}
        ).status_code
        == 200
    )
    exported = client.get(f"/api/recordings/{recording_id}/export")
    assert exported.json()["claims"][0]["anchor_stale"] is True
    assert exported.json()["claims"][0]["quote"] == claim["quote"]
    assert exported.json()["claims"][0]["sources"][0]["notes"] == "Gelezen"
    assert "attachment" in exported.headers["content-disposition"]
    with TestClient(create_app(Settings(data_dir=tmp_path), FakeTranscriber())) as restarted:
        assert restarted.get(f"/api/recordings/{recording_id}").json()["claims"][0]["notes"] == body["notes"]
        assert restarted.delete(f"/api/recordings/{recording_id}").status_code == 204
        assert restarted.get(f"/api/recordings/{recording_id}").status_code == 404
    assert not list((tmp_path / "audio").iterdir())
    assert client.app.state.db.all("SELECT * FROM claims") == []
    assert client.app.state.db.all("SELECT * FROM sources") == []


def test_manual_selection_validation_and_cross_recording_guard(client):
    first, second = upload_ready(client), upload_ready(client)
    segment = first["segments"][0]
    body = {"segment_id": segment["id"], "start_char": 0, "end_char": 12, "quote": segment["text"][:12]}
    assert client.post(f"/api/recordings/{second['id']}/claims", json=body).status_code == 422
    assert (
        client.post(f"/api/recordings/{first['id']}/claims", json={**body, "quote": "Verzonnen"}).status_code
        == 422
    )
    response = client.post(f"/api/recordings/{first['id']}/claims", json=body)
    assert response.status_code == 201
    claim = response.json()["claims"][0]
    assert claim["origin"] == "manual"
    assert client.delete(f"/api/claims/{claim['id']}").status_code == 204
    assert client.patch("/api/claims/missing", json={}).status_code == 422
    assert client.get("/api/recordings/missing").status_code == 404


def test_upload_rejections_and_failed_job(client, tmp_path):
    assert client.post("/api/recordings", files={"file": ("x.exe", b"no")}).status_code == 415
    assert client.post("/api/recordings", files={"file": ("x.wav", b"")}).status_code == 422
    response = client.post("/api/recordings", files={"file": ("x.wav", b"invalid")})
    for _ in range(100):
        result = client.get(f"/api/recordings/{response.json()['id']}").json()
        if result["status"] == "failed":
            break
        time.sleep(0.01)
    assert result["status"] == "failed"
    assert "Geen verstaanbare spraak" in result["error"]
    assert client.post(f"/api/recordings/{result['id']}/suggest").status_code == 409
    with TestClient(
        create_app(Settings(data_dir=tmp_path / "limited", max_upload_bytes=3), FakeTranscriber())
    ) as limited:
        assert limited.post("/api/recordings", files={"file": ("x.wav", b"1234")}).status_code == 413
        assert not list((tmp_path / "limited" / "audio").iterdir())


def test_restart_recovers_interrupted_jobs(client, tmp_path):
    db = client.app.state.db
    db.execute(
        "INSERT INTO recordings (id,name,file_path,status) VALUES ('interrupted','x','x','transcribing')"
    )
    with TestClient(create_app(Settings(data_dir=tmp_path), FakeTranscriber())) as restarted:
        result = restarted.get("/api/recordings/interrupted").json()
        assert result["status"] == "failed" and "herstart" in result["error"]


def test_sources_reject_unsafe_links_and_preserve_provenance(client, monkeypatch):
    recording = upload_ready(client)
    claim = client.post(f"/api/recordings/{recording['id']}/suggest").json()["recording"]["claims"][0]
    base = {"title": "Testbron", "url": "javascript:alert(1)", "excerpt": "", "notes": ""}
    for url in ("javascript:alert(1)", "file:///etc/passwd", "https://user:secret@example.org/"):
        assert client.post(f"/api/claims/{claim['id']}/sources", json={**base, "url": url}).status_code == 422

    async def fake_search(query, *, language, contact):
        assert language == "nl"
        return {
            "sources": [
                {
                    "title": "Provider title",
                    "url": "https://example.org/original",
                    "excerpt": "Provider excerpt",
                    "provider": "Crossref",
                    "query": query,
                    "retrieved_at": "2026-11-29T10:00:00Z",
                }
            ],
            "warnings": ["Wikipedia unavailable"],
        }

    monkeypatch.setattr("app.main.search_sources", fake_search)
    response = client.post(f"/api/claims/{claim['id']}/search", json={"query": "population"})
    assert response.status_code == 200
    assert response.json()["warnings"] == ["Wikipedia unavailable"]
    source = response.json()["sources"][0]
    client.post(f"/api/claims/{claim['id']}/search", json={"query": "population"})
    assert len(client.get(f"/api/recordings/{recording['id']}").json()["claims"][0]["sources"]) == 1
    changed = client.patch(
        f"/api/sources/{source['id']}", json={**base, "url": "https://example.org/changed"}
    ).json()
    assert changed["provider"] == "Handmatig"
    assert json.loads(changed["provenance"])["url"] == source["url"]
    assert client.delete(f"/api/sources/{source['id']}").status_code == 204


def test_worker_keeps_api_available_and_bounds_queue(tmp_path):
    from threading import Event

    release = Event()

    class BlockingTranscriber(FakeTranscriber):
        def transcribe(self, path):
            release.wait(timeout=5)
            return super().transcribe(path)

    with TestClient(create_app(Settings(data_dir=tmp_path), BlockingTranscriber())) as client:
        try:
            responses = [
                client.post("/api/recordings", files={"file": ("x.wav", b"audio")}) for _ in range(3)
            ]
            assert all(response.status_code == 202 for response in responses)
            assert client.get("/api/health").status_code == 200
            assert client.post("/api/recordings", files={"file": ("x.wav", b"audio")}).status_code == 429
            assert client.delete(f"/api/recordings/{responses[0].json()['id']}").status_code == 409
        finally:
            release.set()


def test_suggestion_failure_never_silently_falls_back(client, monkeypatch):
    recording = upload_ready(client)

    async def fail_provider(settings, segments):
        raise ValueError("Invalid model output")

    monkeypatch.setattr("app.main.suggest", fail_provider)
    assert client.post(f"/api/recordings/{recording['id']}/suggest").status_code == 502
    assert client.get(f"/api/recordings/{recording['id']}").json()["claims"] == []


def test_suggestions_do_not_attach_to_concurrently_edited_transcript(client, monkeypatch):
    from app.models import Suggestion

    recording = upload_ready(client)
    segment = recording["segments"][0]

    async def concurrent_edit(settings, segments):
        client.app.state.db.execute("UPDATE segments SET text='Nieuwe tekst' WHERE id=?", (segment["id"],))
        return "ollama", [
            Suggestion(
                segment_id=segment["id"],
                quote=segment["text"],
                reason="Controleer de telling.",
                query="population",
            )
        ]

    monkeypatch.setattr("app.main.suggest", concurrent_edit)
    assert client.post(f"/api/recordings/{recording['id']}/suggest").status_code == 409
    assert client.get(f"/api/recordings/{recording['id']}").json()["claims"] == []


def test_unicode_selection_matches_python_codepoints(client):
    recording = upload_ready(client)
    segment = recording["segments"][0]
    text = "🎙️ Er wonen 20 mensen."
    client.patch(f"/api/segments/{segment['id']}", json={"text": text})
    result = client.post(
        f"/api/recordings/{recording['id']}/claims",
        json={
            "segment_id": segment["id"],
            "start_char": 12,
            "end_char": 21,
            "quote": "20 mensen",
        },
    )
    assert result.status_code == 201
    assert result.json()["claims"][0]["anchor_stale"] is False
