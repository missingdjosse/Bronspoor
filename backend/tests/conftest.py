import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeTranscriber:
    """Deterministic boundary double; never used by the running application."""

    def transcribe(self, path: Path):
        if path.read_bytes() == b"invalid":
            raise ValueError("Geen verstaanbare spraak gevonden.")
        return (
            [
                {"start": 0.0, "end": 4.2, "text": "De bevolking is met 20 procent gestegen."},
                {"start": 4.2, "end": 7.8, "text": "Dat vind ik een interessante ontwikkeling."},
            ],
            "nl",
            7.8,
        )


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(data_dir=tmp_path), FakeTranscriber())
    with TestClient(app) as test_client:
        yield test_client


def upload_ready(client):
    response = client.post(
        "/api/recordings", files={"file": ("interview.wav", b"test boundary audio", "audio/wav")}
    )
    assert response.status_code == 202
    recording_id = response.json()["id"]
    for _ in range(100):
        row = client.get(f"/api/recordings/{recording_id}").json()
        if row["status"] in ("ready", "failed"):
            assert row["status"] == "ready", row
            return row
        time.sleep(0.01)
    pytest.fail("Worker did not finish")


def wait_for_analysis(client, recording_id, expected="completed"):
    for _ in range(200):
        row = client.get(f"/api/recordings/{recording_id}").json()
        if row["analysis_status"] in ("failed", "completed"):
            assert row["analysis_status"] == expected, row
            return row
        time.sleep(0.01)
    pytest.fail("Analysis did not finish")
