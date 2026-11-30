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
    assert result["sources"][1]["metadata"]["relevance"] == {
        "score": 3,
        "signals": [{"kind": "subject", "field": "title", "match": "population"}],
    }
    abstract_only = result["sources"][2]["metadata"]
    assert abstract_only["relevance"] == {
        "score": 2,
        "signals": [{"kind": "subject", "field": "description", "match": "population"}],
    }
    assert abstract_only["authors"] == [] and abstract_only["year"] is None
    assert len(result["sources"]) == 3
    assert all(s["query"] == "population" and s["retrieved_at"] for s in result["sources"])


def test_provider_failure_and_no_results_do_not_fabricate_sources():
    def failure(request):
        return httpx.Response(429, text="Rate limited")

    result = asyncio.run(search_sources("anything", httpx.MockTransport(failure)))
    assert result["sources"] == [] and len(result["warnings"]) == 2
    assert all(
        p.error and p.received is None and p.relevant is None and p.filtered is None
        for p in result["providers"]
    )

    def empty(request):
        return httpx.Response(
            200, json={"pages": []} if request.url.host == "nl.wikipedia.org" else {"message": {"items": []}}
        )

    result = asyncio.run(search_sources("anything", httpx.MockTransport(empty)))
    assert result["sources"] == [] and result["warnings"] == []
    assert all(p.received == p.relevant == p.filtered == 0 for p in result["providers"])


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
    wiki, crossref = result["providers"]
    assert (wiki.received, wiki.relevant, wiki.filtered) == (1, 1, 0)
    assert crossref.error and crossref.received is None


@pytest.mark.parametrize(
    "query", ["staal treksterkte drukbelasting", "steel tensile strength compressive loading"]
)
def test_shared_ranking_accepts_technical_counterexample_and_rejects_generic_overlap(query):
    candidates = [
        ("Donald Trump onder druk om belasting", "Belasting onder druk, kan en worden."),
        ("Steel tariffs under pressure", "Staalbelasting bepaalt de importtarieven."),
        ("Technische overzichtsstudie", "Werk over staal, treksterkte en drukbelasting."),
        ("Tensile strength of steel", "Steels can resist tensile loading, contrary to the claim."),
        ("Polymer tensile strength", "Mechanical properties of polymers under compressive loading."),
        ("Steel is stronger in compression than in tension", ""),
        ("Staal is sterker op druk dan op trek", ""),
    ]

    def handler(request):
        if request.url.host == "api.crossref.org":
            assert request.url.params["query.bibliographic"] == query
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {"title": [title], "DOI": f"10.1234/{i}", "abstract": excerpt}
                            for i, (title, excerpt) in enumerate(candidates)
                        ]
                    }
                },
            )
        assert request.url.params["q"] == query
        return httpx.Response(
            200,
            json={
                "pages": [
                    {"title": title, "key": f"test-{i}", "excerpt": excerpt}
                    for i, (title, excerpt) in enumerate(candidates)
                ]
            },
        )

    decisions = []
    result = asyncio.run(
        search_sources(query, httpx.MockTransport(handler), subject="staal", audit=decisions.append)
    )
    for stats in result["providers"]:
        assert (stats.requested, stats.received, stats.relevant, stats.filtered) == (12, 7, 4, 3)
        assert stats.query == query and stats.error is None
        matches = [source for source in result["sources"] if source["provider"] == stats.provider]
        assert [source["title"] for source in matches] == [candidates[i][0] for i in (3, 5, 6, 2)]
        assert matches[0]["metadata"]["relevance"]["signals"][0] == {
            "kind": "subject",
            "field": "title",
            "match": "steel",
        }
    assert len(decisions) == 14 and sum(d["accepted"] for d in decisions) == 8


@pytest.mark.parametrize(
    "query", ["constructiestaal trekproef drukproef", "structural steel tensile test compression test"]
)
def test_technical_test_names_match_across_languages_with_wikipedia_unavailable(query):
    def handler(request):
        if request.url.host == "nl.wikipedia.org":
            return httpx.Response(500)
        candidates = [
            {"title": ["Tensile tests of structural steel"], "DOI": "10.1234/matching"},
            {"title": ["Drukproeven op constructiestaal"], "DOI": "10.1234/contrast"},
            {"title": ["Belasting op constructiestaal"], "DOI": "10.1234/generic"},
            {"title": ["Trekproef op polymeer"], "DOI": "10.1234/unrelated"},
        ]
        return httpx.Response(200, json={"message": {"items": candidates}})

    result = asyncio.run(search_sources(query, httpx.MockTransport(handler), language="nl"))
    failed, successful = result["providers"]
    assert failed.error and "HTTP 500" in failed.error and failed.received is None
    assert (successful.received, successful.relevant, successful.filtered) == (4, 2, 2)
    assert {source["url"] for source in result["sources"]} == {
        "https://doi.org/10.1234/matching",
        "https://doi.org/10.1234/contrast",
    }


def test_provider_url_and_phrase_boundaries_cannot_admit_invalid_candidates():
    def handler(request):
        if request.url.host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "title": ["Steel tensile testing"],
                                "DOI": "10.1234/valid",
                                "abstract": "A tensile test.",
                            },
                            {"title": ["Steel tensile test"], "DOI": "10.1234/" + "x" * 2100},
                        ]
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "pages": [
                    {
                        "title": "Steel trade",
                        "key": "Steel_trade",
                        "excerpt": "Imports include some tensile",
                        "description": "Tests for polymers",
                    },
                    {
                        "title": "Steel under tension",
                        "key": "Steel_test",
                        "description": "Tensile tests for steel",
                    },
                ]
            },
        )

    decisions = []
    result = asyncio.run(
        search_sources("steel tensile test", httpx.MockTransport(handler), audit=decisions.append)
    )
    assert {(p.received, p.relevant, p.filtered, p.error) for p in result["providers"]} == {(2, 1, 1, None)}
    assert {hit["title"] for hit in result["sources"]} == {"Steel tensile testing", "Steel under tension"}
    assert decisions[0]["signals"] == [{"kind": "subject", "field": "title", "match": "steel"}]
    assert decisions[-1]["reason"] == "Onbruikbare providerlink"


def test_general_terms_cannot_independently_qualify_a_source():
    def handler(request):
        content = (
            {"pages": [{"key": "Druk", "title": "Druk en belasting"}]}
            if request.url.host == "nl.wikipedia.org"
            else {"message": {"items": [{"title": ["Druk en belasting"], "DOI": "10.1234/generic"}]}}
        )
        return httpx.Response(200, json=content)

    result = asyncio.run(search_sources("druk belasting", httpx.MockTransport(handler)))
    assert result["sources"] == []
    assert all((p.received, p.relevant, p.filtered) == (1, 0, 1) for p in result["providers"])


def test_crossref_scores_full_abstract_before_shortening_saved_excerpt():
    def handler(request):
        if request.url.host == "nl.wikipedia.org":
            return httpx.Response(200, json={"pages": []})
        return httpx.Response(
            200,
            json={
                "message": {
                    "items": [
                        {
                            "title": ["A study of steel"],
                            "DOI": "10.1234/long",
                            "abstract": "Algemene inleiding. " * 100 + "We measured tensile strength.",
                        }
                    ]
                }
            },
        )

    result = asyncio.run(search_sources("staal treksterkte", httpx.MockTransport(handler)))
    (hit,) = result["sources"]
    assert len(hit["excerpt"]) == 1500 and "tensile strength" not in hit["excerpt"]
    assert {"kind": "relation", "field": "description", "match": "tensile strength"} in hit["metadata"][
        "relevance"
    ]["signals"]
    crossref = result["providers"][1]
    assert (crossref.received, crossref.relevant, crossref.filtered) == (1, 1, 0)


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
