import json

import httpx
import pytest
from conftest import upload_ready, wait_for_analysis
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

QUESTION = "Intro 🎙️. Is het aantal bezoekers met twintig procent gestegen?"
ANSWER = "Nee, met twaalf procent."
LIMIT = "Maar dat geldt alleen voor juli. Volgende vraag."
TRANSCRIPT = [QUESTION, ANSWER, LIMIT, "De cijfers verschijnen later."]


class Interview:
    def transcribe(self, path):
        return [dict(start=i, end=i + 0.9, text=text) for i, text in enumerate(TRANSCRIPT)], "nl", 4


def span(segment, start=0, end=None):
    text = segment["text"]
    end = len(text) if end is None else end
    return dict(segment_id=segment["id"], start_char=start, end_char=end, quote=text[start:end])


@pytest.fixture
def interview(tmp_path, monkeypatch):
    async def no_proposals(settings, segments):
        return "heuristic", []

    monkeypatch.setattr("app.analysis.suggest", no_proposals)
    with TestClient(create_app(Settings(data_dir=tmp_path), Interview())) as client:
        yield client


def test_partial_unicode_context_persists_survives_retry_and_detects_correction(interview):
    recording = upload_ready(interview)
    first, second, third, _ = recording["segments"]
    spans = [span(first, QUESTION.index("Is")), span(second), span(third, end=LIMIT.index(" Volgende"))]
    path = f"/api/recordings/{recording['id']}"
    created = interview.post(path + "/claims", json={"spans": spans})
    assert created.status_code == 201
    (claim,) = created.json()["claims"]
    expected = "Is het aantal bezoekers met twintig procent gestegen?\nNee, met twaalf procent.\nMaar dat geldt alleen voor juli."
    assert claim["spans"] == spans and claim["quote"] == expected
    repeated = interview.post(path + "/claims", json={"spans": spans})
    assert repeated.status_code == 200 and repeated.json()["claims"] == [claim]
    assert interview.get(path).json()["claims"] == [claim]
    assert interview.get(path + "/export").json()["claims"] == [claim]

    interview.patch(f"/api/segments/{first['id']}", json={"text": QUESTION.replace("twintig", "dertig")})
    (stale,) = interview.get(path).json()["claims"]
    assert stale["anchor_stale"] and stale["quote"] == expected and stale["spans"] == spans
    assert stale["id"] == claim["id"]


def test_invalid_context_ranges_cannot_attach_to_claim(interview):
    first = upload_ready(interview)
    second = upload_ready(interview)
    a, b, c, _ = first["segments"]
    foreign = second["segments"][1]
    path = f"/api/recordings/{first['id']}/claims"
    for spans in (
        [span(a), span(c)],
        [span(b), span(a)],
        [span(a), span(foreign)],
        [span(a, end=2), span(b)],
        [span(a), span(b, 1), span(c)],
        [span(a), span(b, end=len(ANSWER) + 1)],
        [span(a), {**span(b), "quote": "Een verzonnen antwoord."}],
    ):
        assert interview.post(path, json={"spans": spans}).status_code == 422
    assert interview.get(path.removesuffix("/claims")).json()["claims"] == []


def test_context_collision_returns_409_and_keeps_original_claim(interview):
    recording = upload_ready(interview)
    a, b, c, _ = recording["segments"]
    path = f"/api/recordings/{recording['id']}"
    original = interview.post(path + "/claims", json={"spans": [span(a), span(b), span(c)]})
    assert original.status_code == 201
    (claim,) = original.json()["claims"]
    corrected = ANSWER + "\n" + LIMIT
    interview.patch(f"/api/segments/{b['id']}", json={"text": corrected})
    conflicting = interview.post(path + "/claims", json={"spans": [span(a), span({**b, "text": corrected})]})
    assert conflicting.status_code == 409
    assert "ander passagebereik" in conflicting.json()["detail"]
    (saved,) = interview.get(path).json()["claims"]
    assert saved == {**claim, "anchor_stale": True}


def test_extending_context_keeps_claim_metadata_and_disallows_merging(interview):
    recording = upload_ready(interview)
    a, b, c, _ = recording["segments"]
    path = f"/api/recordings/{recording['id']}/claims"
    first = interview.post(path, json=span(b)).json()["claims"][0]
    claim_path = f"/api/claims/{first['id']}"
    fields = {
        "text": first["text"],
        "reason": first["reason"],
        "query": "bezoekers juli",
        "notes": "Maandtotalen opvragen.",
        "status": "investigating",
    }
    assert interview.patch(claim_path, json=fields).status_code == 200
    source = interview.post(
        claim_path + "/sources",
        json={"title": "Eigen bron", "url": "https://example.org", "notes": "Eigen notitie", "excerpt": ""},
    ).json()
    extension = {"spans": [span(a), span(b), span(c)]}
    extended = interview.patch(claim_path + "/context", json=extension)
    assert extended.status_code == 200
    (claim,) = extended.json()["claims"]
    assert claim["id"] == first["id"] and claim["spans"] == extension["spans"]
    assert claim["sources"][0] == source
    assert {key: claim[key] for key in fields} == fields

    second = interview.post(path, json=span(b)).json()["claims"][1]
    response = interview.patch(f"/api/claims/{second['id']}/context", json=extension)
    assert response.status_code == 409
    assert interview.get(path.removesuffix("/claims")).json()["claims"] == [claim, second]


@pytest.mark.parametrize(("start", "end"), [(1, 3), (2, 2), (3, 3)])
def test_ollama_selects_question_answer_and_limitation_in_one_request(tmp_path, monkeypatch, start, end):
    calls = []

    def reply(request):
        calls.append(json.loads(request.content))
        selections = [
            {
                "start_segment_number": start,
                "end_segment_number": end,
                "statement": "Het bezoek steeg in juli met twaalf procent.",
                "claim_type": "statistical",
                "reason": "Controleer de bezoekerstotalen van juli.",
                "query": "bezoekers juli maandtotalen",
            },
            {
                "start_segment_number": 1,
                "end_segment_number": 1,
                "statement": "Het bezoek steeg met twintig procent.",
                "claim_type": "statistical",
                "reason": "Controleer de telling.",
                "query": "bezoekers telling",
            },
        ]
        return httpx.Response(200, json={"message": {"content": json.dumps({"claims": selections})}})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.suggestions.httpx.AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(reply), **kwargs),
    )
    with TestClient(
        create_app(Settings(data_dir=tmp_path, ollama_model="test-double"), Interview())
    ) as client:
        recording = upload_ready(client)
        settled = wait_for_analysis(client, recording["id"])
        (claim,) = settled["claims"]
        assert claim["origin"] == "ollama"
        assert claim["quote"] == "\n".join(TRANSCRIPT[:3])
        assert claim["spans"] == [span(segment) for segment in settled["segments"][:3]]
        assert claim["text"] == claim["quote"]
        assert len(calls) == 1
        assert json.loads(calls[0]["messages"][1]["content"])[2]["text"] == LIMIT
