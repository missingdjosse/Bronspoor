import logging
from pathlib import Path
from threading import Lock
from typing import Protocol
from uuid import uuid4

from .config import Settings
from .db import Database

logger = logging.getLogger(__name__)


class Transcriber(Protocol):
    def transcribe(self, path: Path) -> tuple[list[dict], str, float]: ...


class WhisperTranscriber:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._lock = Lock()

    def transcribe(self, path: Path) -> tuple[list[dict], str, float]:
        # Model loading and generator consumption both happen in the worker.
        with self._lock:
            from faster_whisper import WhisperModel

            if self._model is None:
                self._model = WhisperModel(self.settings.whisper_model, device="cpu", compute_type="int8")
            segments, info = self._model.transcribe(
                str(path), task="transcribe", language=None, beam_size=5, vad_filter=True
            )
            if info.duration > self.settings.max_duration_seconds:
                raise ValueError("De opname is langer dan 30 minuten.")
            result = [
                {"start": s.start, "end": s.end, "text": s.text.strip()} for s in segments if s.text.strip()
            ]
            if not result:
                raise ValueError("Geen verstaanbare spraak gevonden.")
            return result, info.language, info.duration


def process_recording(db: Database, transcriber: Transcriber, recording_id: str, path: Path) -> None:
    db.execute("UPDATE recordings SET status='transcribing' WHERE id=?", (recording_id,))
    try:
        segments, language, duration = transcriber.transcribe(path)
        with db.connect() as conn:
            conn.executemany(
                "INSERT INTO segments (id,recording_id,start,end,text) VALUES (?,?,?,?,?)",
                [(str(uuid4()), recording_id, s["start"], s["end"], s["text"]) for s in segments],
            )
            conn.execute(
                "UPDATE recordings SET status='ready',language=?,duration=?,error=NULL WHERE id=?",
                (language, duration, recording_id),
            )
    except Exception as exc:
        logger.exception("Transcription failed for %s", recording_id)
        message = (
            str(exc)
            if isinstance(exc, ValueError)
            else "Transcriptie mislukt. Controleer het audiobestand en de modelinstallatie; zie de serverlog."
        )
        db.execute("UPDATE recordings SET status='failed',error=? WHERE id=?", (message, recording_id))
