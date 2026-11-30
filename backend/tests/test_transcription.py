from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.config import Settings
from app.transcription import WhisperTranscriber


@pytest.mark.parametrize(
    ("configured", "expected_language"),
    [(None, None), (" NL ", "nl")],
)
def test_whisper_uses_configured_language_and_keeps_automatic_default(
    monkeypatch, tmp_path, configured, expected_language
):
    if configured is None:
        monkeypatch.delenv("WHISPER_LANGUAGE", raising=False)
    else:
        monkeypatch.setenv("WHISPER_LANGUAGE", configured)

    language = expected_language or "en"
    text = "Brussel is de hoofdstad van België." if language == "nl" else "The train arrived."
    model = Mock(supported_languages=["nl", "en"])
    model.transcribe.return_value = (
        iter([SimpleNamespace(start=0.4, end=2.6, text=text)]),
        SimpleNamespace(language=language, duration=3.0),
    )
    monkeypatch.setattr("faster_whisper.WhisperModel", Mock(return_value=model))
    audio = tmp_path / "recording.webm"

    assert WhisperTranscriber(Settings()).transcribe(audio) == (
        [{"start": 0.4, "end": 2.6, "text": text}],
        language,
        3.0,
    )
    model.transcribe.assert_called_once_with(
        str(audio), task="transcribe", language=expected_language, beam_size=5, vad_filter=True
    )


def test_whisper_rejects_language_unsupported_by_the_model(monkeypatch, tmp_path):
    model = Mock(supported_languages=["en"])
    monkeypatch.setattr("faster_whisper.WhisperModel", Mock(return_value=model))

    with pytest.raises(ValueError, match="WHISPER_LANGUAGE wordt niet ondersteund"):
        WhisperTranscriber(Settings(whisper_language="nl")).transcribe(tmp_path / "recording.webm")

    model.transcribe.assert_not_called()
