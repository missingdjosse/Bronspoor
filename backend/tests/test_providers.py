import asyncio

import httpx
import pytest

from app.config import Settings
from app.search import search_sources
from app.suggestions import heuristic_suggestions, suggest


def test_provider_results_are_derived_from_responses_and_html_is_plain():
    def handler(request):
        if request.url.host == "nl.wikipedia.org":
            return httpx.Response(
                200,
                json={
                    "pages": [
                        {
                            "title": "Bevolking",
                            "key": "Bevolking",
                            "excerpt": "<b>20</b> &amp; meer",
                        }
                    ]
                },
            )
        assert request.url.params["query.bibliographic"] == "population"
        return httpx.Response(
            200,
            json={
                "message": {
                    "items": [
                        {
                            "title": ["Unrelated study"],
                            "DOI": "10.1234/irrelevant",
                        },
                        {
                            "title": ["A different study"],
                            "DOI": "10.1234/abstract",
                            "abstract": "A population was sampled.",
                            "published": None,
                        },
                        {
                            "title": ["Population study"],
                            "DOI": "10.1234/test",
                            "published": {"date-parts": [[2020]]},
                            "abstract": "<jats:p>Study &amp; data</jats:p>",
                            "resource": {"primary": {"URL": "https://example.org/article"}},
                        },
                    ]
                }
            },
        )

    result = asyncio.run(search_sources("population", httpx.MockTransport(handler)))
    assert result["warnings"] == []
    assert result["sources"][0]["excerpt"] == "20 & meer"
    assert result["sources"][1]["url"] == "https://doi.org/10.1234/test"
    assert result["sources"][1]["metadata"]["year"] == 2020
    assert result["sources"][1]["metadata"]["original_url"] == "https://example.org/article"
    assert result["sources"][1]["metadata"]["title_terms"] == ["population"]
    abstract_only = result["sources"][2]["metadata"]
    assert abstract_only["title_terms"] == [] and abstract_only["abstract_terms"] == ["population"]
    assert abstract_only["authors"] == [] and abstract_only["year"] is None
    assert len(result["sources"]) == 3
    assert all(s["query"] == "population" and s["retrieved_at"] for s in result["sources"])


def test_provider_failure_and_no_results_do_not_fabricate_sources():
    def failure(request):
        return httpx.Response(429, text="Rate limited")

    result = asyncio.run(search_sources("anything", httpx.MockTransport(failure)))
    assert result["sources"] == [] and len(result["warnings"]) == 2

    def empty(request):
        return httpx.Response(
            200, json={"pages": []} if request.url.host == "nl.wikipedia.org" else {"message": {"items": []}}
        )

    assert asyncio.run(search_sources("anything", httpx.MockTransport(empty))) == {
        "sources": [],
        "warnings": [],
    }


def test_german_wikipedia_route_preserves_results_during_crossref_failure():
    def handler(request):
        if request.url.host == "api.crossref.org":
            return httpx.Response(503)
        assert request.url.host == "de.wikipedia.org"
        assert request.url.path == "/w/rest.php/v1/search/page"
        assert request.url.params["q"] == "Klimawandel"
        assert "https://example.org/project" in request.headers["User-Agent"]
        return httpx.Response(200, json={"pages": [{"key": "Klimawandel", "title": "Klimawandel"}]})

    result = asyncio.run(
        search_sources(
            "Klimawandel", httpx.MockTransport(handler), language="de", contact="https://example.org/project"
        )
    )
    assert result["sources"][0]["url"] == "https://de.wikipedia.org/wiki/Klimawandel"
    assert len(result["warnings"]) == 1 and "HTTP 503" in result["warnings"][0]


def test_heuristics_skip_opinions_and_bound_suggestions():
    assert heuristic_suggestions([{"id": "a", "text": "Ik vind dit een mooi verhaal."}]) == []
    assert len(heuristic_suggestions([{"id": "a", "text": "De groei is 20 procent. " * 30}])) == 12


def test_ollama_copies_selected_segment_and_rejects_unknown_segments_and_sources(monkeypatch):
    segment = {"id": "s", "text": "Er wonen 20 mensen."}
    payload = {
        "claims": [
            {
                "start_segment_number": 1,
                "end_segment_number": 1,
                "statement": "Er wonen 20 mensen.",
                "claim_type": "statistical",
                "reason": "Controleer de telling.",
                "query": "bevolking telling",
            }
        ]
    }

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, json):
            assert json["format"]["type"] == "object"
            prompt = json["messages"][0]["content"]
            assert "een concrete verificatiestap" in prompt and "vergelijkingsbasis" in prompt
            return httpx.Response(
                200,
                json={"message": {"content": __import__("json").dumps(payload)}},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("app.suggestions.httpx.AsyncClient", FakeClient)
    provider, result = asyncio.run(suggest(Settings(ollama_model="test-local"), [segment]))
    assert provider == "ollama" and result[0].spans[0].quote == segment["text"]
    assert result[0].claim_type == "statistical"
    payload["claims"][0]["reason"] = "De bewering is onjuist."
    assert asyncio.run(suggest(Settings(ollama_model="test-local"), [segment])) == ("ollama", [])
    payload["claims"][0]["reason"] = "Controleer de telling."
    payload["claims"][0]["end_segment_number"] = 2
    with pytest.raises(ValueError, match="ongeldig passagebereik"):
        asyncio.run(suggest(Settings(ollama_model="test-local"), [segment]))
    payload["claims"][0]["end_segment_number"] = 1
    payload["claims"][0]["quote"] = "Er wonen 200 mensen."
    with pytest.raises(ValueError):
        asyncio.run(suggest(Settings(ollama_model="test-local"), [segment]))
    del payload["claims"][0]["quote"]
    payload["claims"][0]["sources"] = ["https://invented.example"]
    with pytest.raises(ValueError):
        asyncio.run(suggest(Settings(ollama_model="test-local"), [segment]))

    del payload["claims"][0]["sources"]
    examples = [
        {"id": "1", "text": "Er wonen 20 mensen."},
        {"id": "2", "text": "België werd in 1830 onafhankelijk."},
        {"id": "3", "text": "Bij standaardluchtdruk kookt water bij 100 graden Celsius."},
        {"id": "4", "text": "Ik vind dat 30 mensen te veel zijn."},
        {"id": "5", "text": "Dit is een synthetische test opname."},
        {"id": "6", "text": "Er wonen 20 mensen."},
        {"id": "7", "text": "De cijfers zijn hoger."},
        {"id": "8", "text": "Er gebeurt van alles in de wereld."},
    ]
    first = payload["claims"][0]
    payload["claims"] = [
        first,
        {
            **first,
            "start_segment_number": 2,
            "end_segment_number": 2,
            "statement": examples[1]["text"],
            "claim_type": "historical",
        },
        {
            **first,
            "start_segment_number": 3,
            "end_segment_number": 3,
            "statement": examples[2]["text"],
            "claim_type": "scientific",
        },
        {**first, "start_segment_number": 4, "end_segment_number": 4, "statement": "30 mensen zijn te veel."},
        {
            **first,
            "start_segment_number": 5,
            "end_segment_number": 5,
            "statement": "De opname is synthetisch.",
        },
        {**first, "start_segment_number": 6, "end_segment_number": 6, "statement": "er wonen 20 mensen!"},
        {
            **first,
            "start_segment_number": 7,
            "end_segment_number": 7,
            "statement": "De cijfers zijn met 20 procent gestegen.",
        },
        {
            **first,
            "start_segment_number": 7,
            "end_segment_number": 7,
            "statement": "Daar was het toen hoger.",
        },
        {
            **first,
            "start_segment_number": 8,
            "end_segment_number": 8,
            "statement": "Er gebeurt van alles in de wereld.",
        },
    ]
    _, result = asyncio.run(suggest(Settings(ollama_model="test-local"), examples))
    assert [claim.claim_type for claim in result] == [
        "statistical",
        "historical",
        "scientific",
        "statistical",
    ]
    assert [claim.spans[0].quote for claim in result] == [examples[i]["text"] for i in (0, 1, 2, 5)]
    correction = [
        {"id": "old", "text": "Het bezoek steeg met 20 procent."},
        {"id": "new", "text": "Correctie, het was 12 procent."},
    ]
    payload["claims"] = [{**first, "statement": "Het bezoek steeg met 20 procent."}]
    _, result = asyncio.run(suggest(Settings(ollama_model="test-local"), correction))
    (proposal,) = result
    assert [span.quote for span in proposal.spans] == [segment["text"] for segment in correction]
    assert proposal.statement is None
    elliptic = [
        {"id": "q", "text": "Is het aantal bezoekers met 20 procent gestegen?"},
        {"id": "a", "text": "Met 12 procent."},
        {"id": "l", "text": "Alleen in juli."},
    ]
    payload["claims"] = [
        {
            **first,
            "start_segment_number": 2,
            "end_segment_number": 2,
            "statement": "Het aantal bezoekers groeide met 12 procent.",
        }
    ]
    _, result = asyncio.run(suggest(Settings(ollama_model="test-local"), elliptic))
    (proposal,) = result
    assert [(span.segment_id, span.quote) for span in proposal.spans] == [
        (segment["id"], segment["text"]) for segment in elliptic
    ]
    assert proposal.statement is None
    payload["claims"] = []
    assert asyncio.run(suggest(Settings(ollama_model="test-local"), examples)) == ("ollama", [])
