import json
import time

import pytest
from conftest import FakeTranscriber, upload_ready, wait_for_analysis
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import ClaimSpan, SourceView, Suggestion


def test_ai_deduplicates_only_identical_context_and_keeps_distinct_references(client, monkeypatch):
    async def select_passages(settings, segments):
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
                reason="Controleer de telling.",
                query="bevolkingsgroei telling",
                statement=statement,
                claim_type="statistical",
            )
            for segment, statement in [
                (segments[0], "De bevolking groeide met 20 procent."),
                (segments[0], "de bevolking groeide met 20 procent!"),
                (segments[1], "de bevolking groeide met 20 procent!"),
            ]
        ]

    monkeypatch.setattr("app.analysis.suggest", select_passages)
    recording = upload_ready(client)
    result = wait_for_analysis(client, recording["id"])
    assert len(result["claims"]) == 2
    assert result["claims"][1]["quote"] == recording["segments"][1]["text"]
    claim = result["claims"][0]
    assert claim["text"] == "De bevolking groeide met 20 procent."
    assert claim["quote"] == recording["segments"][0]["text"] and claim["claim_type"] == "statistical"
    assert client.post(f"/api/recordings/{recording['id']}/suggest").json()["claims"] == result["claims"]


def test_complete_editorial_flow_and_persistence(client, tmp_path):
    recording = upload_ready(client)
    recording_id = recording["id"]
    assert "file_path" not in recording
    assert recording["segments"][0]["end"] == 4.2
    assert client.get(f"/api/recordings/{recording_id}/audio").content == b"test boundary audio"
    suggestions = wait_for_analysis(client, recording_id)
    assert suggestions["analysis_provider"] == "heuristic"
    claims = suggestions["claims"]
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
    repeated = client.post(f"/api/recordings/{recording_id}/suggest").json()["claims"]
    assert len(repeated) == 1 and repeated[0]["text"] == body["text"]
    same_anchor = client.post(
        f"/api/recordings/{recording_id}/claims",
        json={key: claim[key] for key in ("segment_id", "start_char", "end_char", "quote")},
    )
    assert same_anchor.status_code == 200
    assert same_anchor.json()["claims"] == repeated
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
    claim = next(item for item in response.json()["claims"] if item["origin"] == "manual")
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
    claim = wait_for_analysis(client, recording["id"])["claims"][0]
    base = {"title": "Testbron", "url": "javascript:alert(1)", "excerpt": "", "notes": ""}
    for url in ("javascript:alert(1)", "file:///etc/passwd", "https://user:secret@example.org/"):
        assert client.post(f"/api/claims/{claim['id']}/sources", json={**base, "url": url}).status_code == 422

    async def fake_search(query, *, language, contact, subject):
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
            "providers": [],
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
    assert changed["metadata"]["search_url"] == source["url"]
    retried = client.post(f"/api/claims/{claim['id']}/search", json={"query": "new population terms"})
    assert retried.status_code == 200
    assert retried.json()["found"] == 1
    assert retried.json()["new_source_ids"] == []
    assert retried.json()["sources"] == [changed]
    assert client.delete(f"/api/sources/{source['id']}").status_code == 204


@pytest.mark.parametrize("suffix", ["x" * 2100, ("x " * 800) + "x"])
def test_legacy_invalid_provider_url_does_not_block_reading_the_source(suffix):
    original = "https://doi.org/10.1234/" + suffix
    source = SourceView(
        id="source",
        claim_id="claim",
        title="Legacy",
        url=original,
        excerpt="",
        provider="Crossref",
        query="steel",
        retrieved_at="2026-11-29T10:00:00Z",
        notes="Bewaarde notitie",
        provenance=json.dumps({"url": original}),
    ).model_dump(mode="json")
    assert source["metadata"]["search_url"] is None
    assert source["url"] == original and source["notes"] == "Bewaarde notitie"


def test_late_search_keeps_newer_query_and_previous_sources(client, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started, release = Event(), Event()
    recording = upload_ready(client)
    claim = wait_for_analysis(client, recording["id"])["claims"][0]
    path = f"/api/claims/{claim['id']}"
    previous = client.post(
        path + "/sources",
        json={
            "title": "Bewaarde bron",
            "url": "https://example.org/old",
            "excerpt": "",
            "notes": "Bewaar mijn notitie",
        },
    ).json()

    def candidate(query, url):
        return {
            "title": query,
            "url": url,
            "excerpt": "",
            "provider": "Wikipedia",
            "query": query,
            "retrieved_at": "2026-11-29T10:00:00Z",
        }

    async def search(query, *, subject, language, contact):
        assert subject == "staal"
        urls = [previous["url"], "https://example.org/b"]
        if query == "staal oude term":
            started.set()
            assert await asyncio.to_thread(release.wait, 5)
            urls.append("https://example.org/a")
        return {
            "sources": [candidate(query, url) for url in urls],
            "warnings": [],
            "providers": [],
        }

    monkeypatch.setattr("app.main.search_sources", search)
    search_path = path + "/search"
    with ThreadPoolExecutor(max_workers=1) as pool:
        older = pool.submit(client.post, search_path, json={"query": "staal oude term", "subject": "staal"})
        try:
            assert started.wait(5)
            newer = client.post(search_path, json={"query": "staal nieuwe term", "subject": "staal"})
            assert newer.status_code == 200
            new_source = next(
                source for source in newer.json()["sources"] if source["id"] in newer.json()["new_source_ids"]
            )
            changed_source = client.patch(
                f"/api/sources/{new_source['id']}",
                json={
                    "title": "Aangepaste titel",
                    "url": "https://example.org/b-review",
                    "excerpt": "Aangepaste samenvatting",
                    "notes": "Beoordeling van de journalist",
                },
            )
            assert changed_source.status_code == 200
            edited = client.patch(
                path,
                json={"text": claim["text"], "reason": claim["reason"], "notes": "Nieuw onderzoek"},
            )
            assert edited.status_code == 200
            assert edited.json()["query"] == "staal nieuwe term"
        finally:
            release.set()
        assert older.result(timeout=5).status_code == 200
    saved = client.get(f"/api/recordings/{recording['id']}").json()["claims"][0]
    assert saved["query"] == "staal nieuwe term"
    assert saved["notes"] == "Nieuw onderzoek"
    by_url = {source["url"]: source for source in saved["sources"]}
    assert by_url[previous["url"]] == previous
    assert "https://example.org/b" not in by_url
    assert by_url["https://example.org/b-review"] == changed_source.json()
    assert by_url["https://example.org/b-review"]["query"] == "staal nieuwe term"
    assert by_url["https://example.org/a"]["query"] == "staal oude term"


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
    async def fail_provider(settings, segments):
        raise ValueError("Invalid model output")

    monkeypatch.setattr("app.analysis.suggest", fail_provider)
    recording = upload_ready(client)
    failed = wait_for_analysis(client, recording["id"], "failed")
    assert failed["status"] == "ready" and failed["claims"] == []

    async def recovered_provider(settings, segments):
        return "heuristic", []

    monkeypatch.setattr("app.analysis.suggest", recovered_provider)
    assert client.post(f"/api/recordings/{recording['id']}/suggest").status_code == 202
    assert wait_for_analysis(client, recording["id"])["claims"] == []


def test_suggestions_do_not_attach_to_concurrently_edited_transcript(client, monkeypatch):
    async def concurrent_edit(settings, segments):
        import asyncio

        segment = segments[0]
        response = await asyncio.to_thread(
            client.patch, f"/api/segments/{segment['id']}", json={"text": "Nieuwe tekst"}
        )
        assert response.status_code == 200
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
                reason="Controleer de telling.",
                query="population",
            )
        ]

    monkeypatch.setattr("app.analysis.suggest", concurrent_edit)
    recording = upload_ready(client)
    settled = wait_for_analysis(client, recording["id"], "failed")
    assert settled["claims"] == [] and "gewijzigd" in settled["analysis_error"]
    assert settled["segments"][0]["text"] == "Nieuwe tekst"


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
    manual = next(claim for claim in result.json()["claims"] if claim["origin"] == "manual")
    assert manual["anchor_stale"] is False
