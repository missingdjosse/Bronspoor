"""Opt-in smoke test against a running backend, with real Whisper and live search.

Run from the repository root: .venv/Scripts/python scripts/smoke.py
Requires artifacts/synthetisch-interview-nl.wav; see create-test-audio.ps1.
"""

import argparse
import json
import time
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--provider", choices=["heuristic", "ollama"], default="heuristic")
parser.add_argument("--port", type=int, default=8000)
args = parser.parse_args()
with httpx.Client(base_url=f"http://127.0.0.1:{args.port}/api", timeout=130) as client:
    with (root / "artifacts/synthetisch-interview-nl.wav").open("rb") as audio:
        response = client.post(
            "/recordings",
            files={"file": ("Synthetische testopname.wav", audio, "audio/wav")},
        )
    response.raise_for_status()
    recording_id = response.json()["id"]
    for _ in range(180):
        result = client.get(f"/recordings/{recording_id}").json()
        if result["status"] in ("ready", "failed"):
            break
        time.sleep(1)
    assert result["status"] == "ready", result
    assert result["language"] == "nl", result
    assert any("water" in s["text"].lower() for s in result["segments"]), result
    assert all(0 <= s["start"] < s["end"] for s in result["segments"]), result
    for _ in range(135):
        suggested = client.get(f"/recordings/{recording_id}").json()
        if suggested["analysis_status"] in ("completed", "failed"):
            break
        time.sleep(1)
    assert suggested["analysis_status"] == "completed", suggested
    assert suggested["analysis_provider"] == args.provider, suggested
    claims = suggested["claims"]
    assert claims and all(
        c["origin"] == args.provider and c["reason"] for c in claims
    ), suggested
    segments = {s["id"]: s["text"] for s in result["segments"]}
    assert all(
        "\n".join(
            segments[s["segment_id"]][s["start_char"] : s["end_char"]]
            for s in c["spans"]
        )
        == c["quote"]
        for c in claims
    )
    search_results = []
    for query in ("kookpunt water", "water boiling temperature atmospheric pressure"):
        response = client.post(
            f"/claims/{claims[0]['id']}/search", json={"query": query}
        )
        response.raise_for_status()
        search_results.append(response.json())
    provider_names = {s["provider"] for s in search_results[-1]["sources"]}
    assert {"Wikipedia", "Crossref"} <= provider_names, search_results
    saved = client.get(f"/recordings/{recording_id}").json()
    assert saved["claims"][0]["id"] == claims[0]["id"]
    evidence = {
        "transcript": result,
        "suggestions": suggested,
        "search": search_results,
    }
    (root / f"artifacts/smoke-evidence-{args.provider}.json").write_text(
        json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "status": result["status"],
                "segments": len(result["segments"]),
                "language": result["language"],
                "provider": args.provider,
                "claims": len(claims),
                "sources": len(search_results[-1]["sources"]),
                "source_providers": sorted(provider_names),
                "warnings": [
                    warning
                    for search in search_results
                    for warning in search["warnings"]
                ],
            },
            ensure_ascii=False,
        )
    )
    # Keep the UI clean; the evidence file is local and ignored by git.
    client.delete(f"/recordings/{recording_id}").raise_for_status()
