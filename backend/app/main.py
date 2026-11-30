import asyncio
import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError

from .config import Settings
from .db import Database
from .models import (
    ClaimCreate,
    ClaimEdit,
    ClaimRecord,
    HealthView,
    RecordingSummary,
    RecordingView,
    SearchRequest,
    SearchResponse,
    SegmentEdit,
    SegmentView,
    SourceEdit,
    SourceView,
    SuggestionResponse,
)
from .search import search_sources
from .suggestions import claim_key, suggest
from .transcription import Transcriber, WhisperTranscriber, process_recording

logger = logging.getLogger(__name__)
AUDIO_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
    ".flac": "audio/flac",
}


def create_app(settings: Settings | None = None, transcriber: Transcriber | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.data_dir / "bronspoor.sqlite3")
    engine = transcriber or WhisperTranscriber(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize()
        (settings.data_dir / "audio").mkdir(exist_ok=True)
        app.state.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")
        app.state.jobs = set()
        app.state.uploads_in_progress = 0
        yield
        app.state.worker.shutdown(wait=True)

    app = FastAPI(title="Bronspoor", version="0.1.0", lifespan=lifespan)
    app.state.db = db
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(sqlite3.Error)
    async def database_error(request: Request, exc: sqlite3.Error):
        logger.exception("Database error", exc_info=exc)
        return JSONResponse(
            status_code=503, content={"detail": "Opslaan is tijdelijk niet mogelijk. Probeer opnieuw."}
        )

    def require(table: str, object_id: str) -> dict:
        # table is an internal constant, never request input.
        row = db.one(f"SELECT * FROM {table} WHERE id=?", (object_id,))
        if row is None:
            raise HTTPException(404, "Niet gevonden.")
        return row

    def detail(recording_id: str) -> dict:
        row = require("recordings", recording_id)
        row.pop("file_path")
        row["segments"] = db.all(
            "SELECT * FROM segments WHERE recording_id=? ORDER BY start", (recording_id,)
        )
        claims = db.all("SELECT * FROM claims WHERE recording_id=? ORDER BY rowid", (recording_id,))
        segments = {s["id"]: s["text"] for s in row["segments"]}
        for claim in claims:
            claim["anchor_stale"] = (
                segments[claim["segment_id"]][claim["start_char"] : claim["end_char"]] != claim["quote"]
            )
            claim["sources"] = db.all("SELECT * FROM sources WHERE claim_id=? ORDER BY rowid", (claim["id"],))
        row["claims"] = claims
        return row

    @app.get("/api/health", response_model=HealthView)
    def health():
        return {
            "status": "ok",
            "suggestion_provider": "ollama" if settings.ollama_model else "heuristic",
            "ollama_model": settings.ollama_model or None,
            "whisper_model": settings.whisper_model,
        }

    @app.get("/api/recordings", response_model=list[RecordingSummary])
    def recordings():
        return db.all(
            "SELECT id,name,status,error,language,duration,created_at FROM recordings ORDER BY created_at DESC"
        )

    @app.post("/api/recordings", status_code=202, response_model=RecordingView)
    async def upload(file: UploadFile):
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in AUDIO_TYPES:
            await file.close()
            raise HTTPException(415, "Kies WAV, MP3, M4A, MP4, OGG, WebM of FLAC.")
        if len(app.state.jobs) + app.state.uploads_in_progress >= 3:
            await file.close()
            raise HTTPException(429, "Er staan al drie transcripties in de wachtrij. Wacht even.")
        recording_id = str(uuid4())
        path = settings.data_dir / "audio" / f"{recording_id}{suffix}"
        size = 0
        app.state.uploads_in_progress += 1
        try:
            with path.open("wb") as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > settings.max_upload_bytes:
                        raise HTTPException(413, "Het bestand is groter dan 100 MB.")
                    out.write(chunk)
            if size == 0:
                raise HTTPException(422, "Het audiobestand is leeg.")
            db.execute(
                "INSERT INTO recordings (id,name,file_path,status) VALUES (?,?,?,'queued')",
                (recording_id, (file.filename or "Opname")[:250], str(path)),
            )
        except Exception:
            path.unlink(missing_ok=True)
            raise
        finally:
            await file.close()
            app.state.uploads_in_progress -= 1
        future = asyncio.get_running_loop().run_in_executor(
            app.state.worker, process_recording, db, engine, recording_id, path
        )
        app.state.jobs.add(future)
        future.add_done_callback(app.state.jobs.discard)
        return detail(recording_id)

    @app.get("/api/recordings/{recording_id}", response_model=RecordingView)
    def get_recording(recording_id: str):
        return detail(recording_id)

    @app.get("/api/recordings/{recording_id}/audio")
    def audio(recording_id: str):
        row = require("recordings", recording_id)
        path = Path(row["file_path"])
        if not path.is_file():
            raise HTTPException(404, "Audiobestand ontbreekt.")
        return FileResponse(path, media_type=AUDIO_TYPES[path.suffix])

    @app.get("/api/recordings/{recording_id}/export")
    def export(recording_id: str):
        return JSONResponse(
            detail(recording_id),
            headers={"Content-Disposition": f'attachment; filename="bronspoor-{recording_id}.json"'},
        )

    @app.delete("/api/recordings/{recording_id}", status_code=204)
    def delete_recording(recording_id: str):
        row = require("recordings", recording_id)
        if row["status"] in ("queued", "transcribing"):
            raise HTTPException(409, "Wacht tot de transcriptie is voltooid.")
        Path(row["file_path"]).unlink(missing_ok=True)
        db.execute("DELETE FROM recordings WHERE id=?", (recording_id,))

    @app.patch("/api/segments/{segment_id}", response_model=SegmentView)
    def edit_segment(segment_id: str, body: SegmentEdit):
        require("segments", segment_id)
        db.execute("UPDATE segments SET text=? WHERE id=?", (body.text, segment_id))
        return require("segments", segment_id)

    @app.post("/api/recordings/{recording_id}/claims", status_code=201, response_model=RecordingView)
    def create_claim(recording_id: str, body: ClaimCreate):
        require("recordings", recording_id)
        segment = require("segments", body.segment_id)
        if (
            segment["recording_id"] != recording_id
            or segment["text"][body.start_char : body.end_char] != body.quote
            or body.end_char > len(segment["text"])
        ):
            raise HTTPException(
                422,
                "Selectie komt niet overeen met het opgeslagen transcript. Vernieuw en selecteer opnieuw.",
            )
        claim_id = str(uuid4())
        db.execute(
            "INSERT OR IGNORE INTO claims (id,recording_id,segment_id,start_char,end_char,quote,text,reason,query,origin) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                claim_id,
                recording_id,
                body.segment_id,
                body.start_char,
                body.end_char,
                body.quote,
                body.quote,
                "Handmatig gemarkeerd. Controleer de oorspronkelijke bron en context.",
                body.quote[:300],
                "manual",
            ),
        )
        return detail(recording_id)

    @app.post("/api/recordings/{recording_id}/suggest", response_model=SuggestionResponse)
    async def suggestions(recording_id: str):
        row = require("recordings", recording_id)
        if row["status"] != "ready":
            raise HTTPException(409, "Het transcript is nog niet beschikbaar.")
        segments = db.all("SELECT * FROM segments WHERE recording_id=? ORDER BY start", (recording_id,))
        try:
            provider, proposals = await suggest(settings, segments)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ValidationError) as exc:
            logger.warning("Suggestion provider failed (%s)", type(exc).__name__)
            raise HTTPException(
                502,
                "Claimsuggesties niet beschikbaar. Controleer Ollama en het model. Je kunt passages zelf markeren.",
            ) from exc
        # Recheck the transcript after the remote call to avoid anchoring to edited text.
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = {
                r["id"]: r["text"]
                for r in conn.execute("SELECT id,text FROM segments WHERE recording_id=?", (recording_id,))
            }
            if any(current.get(s["id"]) != s["text"] for s in segments):
                raise HTTPException(409, "Het transcript is ondertussen gewijzigd. Vraag opnieuw suggesties.")
            existing_keys = {
                claim_key(claim["text"])
                for claim in conn.execute("SELECT text FROM claims WHERE recording_id=?", (recording_id,))
            }
            added = 0
            for proposal in proposals:
                statement = proposal.statement or proposal.quote
                key = claim_key(statement)
                if key in existing_keys:
                    continue
                start = current[proposal.segment_id].index(proposal.quote)
                inserted = conn.execute(
                    "INSERT OR IGNORE INTO claims (id,recording_id,segment_id,start_char,end_char,quote,text,reason,query,origin,claim_type) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(uuid4()),
                        recording_id,
                        proposal.segment_id,
                        start,
                        start + len(proposal.quote),
                        proposal.quote,
                        statement,
                        proposal.reason,
                        proposal.query,
                        provider,
                        proposal.claim_type,
                    ),
                )
                if inserted.rowcount:
                    existing_keys.add(key)
                    added += 1
        return {
            "provider": provider,
            "recording": detail(recording_id),
            "added": added,
            "scope": "Ollama analyseert maximaal de eerste 16.000 tekens; maximaal 12 suggesties per aanvraag."
            if provider == "ollama"
            else "Herkenningsregels voor getallen en vergelijkingen; maximaal 12 suggesties per aanvraag.",
        }

    @app.patch("/api/claims/{claim_id}", response_model=ClaimRecord)
    def edit_claim(claim_id: str, body: ClaimEdit):
        require("claims", claim_id)
        db.execute(
            "UPDATE claims SET text=?,reason=?,query=?,notes=?,status=? WHERE id=?",
            (body.text, body.reason, body.query, body.notes, body.status, claim_id),
        )
        return require("claims", claim_id)

    @app.delete("/api/claims/{claim_id}", status_code=204)
    def delete_claim(claim_id: str):
        require("claims", claim_id)
        db.execute("DELETE FROM claims WHERE id=?", (claim_id,))

    @app.post("/api/claims/{claim_id}/search", response_model=SearchResponse)
    async def search(claim_id: str, body: SearchRequest):
        claim = require("claims", claim_id)
        recording = require("recordings", claim["recording_id"])
        result = await search_sources(
            body.query, language=recording["language"], contact=settings.source_contact
        )
        with db.connect() as conn:
            if not conn.execute("SELECT id FROM claims WHERE id=?", (claim_id,)).fetchone():
                raise HTTPException(404, "De claim werd ondertussen verwijderd.")
            conn.execute("UPDATE claims SET query=? WHERE id=?", (body.query, claim_id))
            for source in result["sources"]:
                conn.execute(
                    "INSERT OR IGNORE INTO sources (id,claim_id,title,url,excerpt,provider,query,retrieved_at,provenance) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        str(uuid4()),
                        claim_id,
                        source["title"],
                        source["url"],
                        source["excerpt"],
                        source["provider"],
                        source["query"],
                        source["retrieved_at"],
                        json.dumps(source, ensure_ascii=False),
                    ),
                )
        return {
            "sources": db.all("SELECT * FROM sources WHERE claim_id=? ORDER BY rowid", (claim_id,)),
            "warnings": result["warnings"],
            "found": len(result["sources"]),
        }

    @app.post("/api/claims/{claim_id}/sources", status_code=201, response_model=SourceView)
    def add_source(claim_id: str, body: SourceEdit):
        require("claims", claim_id)
        source_id = str(uuid4())
        existing = db.one("SELECT id FROM sources WHERE claim_id=? AND url=?", (claim_id, str(body.url)))
        if existing:
            raise HTTPException(409, "Deze bron is al gekoppeld.")
        db.execute(
            "INSERT INTO sources (id,claim_id,title,url,excerpt,notes,provider,query,retrieved_at,provenance) VALUES (?,?,?,?,?,?,'Handmatig','',?,?)",
            (
                source_id,
                claim_id,
                body.title,
                str(body.url),
                body.excerpt,
                body.notes,
                datetime.now(timezone.utc).isoformat(),
                json.dumps({"kind": "user_supplied", "url": str(body.url)}),
            ),
        )
        return require("sources", source_id)

    @app.patch("/api/sources/{source_id}", response_model=SourceView)
    def edit_source(source_id: str, body: SourceEdit):
        row = require("sources", source_id)
        duplicate = db.one(
            "SELECT id FROM sources WHERE claim_id=? AND url=? AND id<>?",
            (row["claim_id"], str(body.url), source_id),
        )
        if duplicate:
            raise HTTPException(409, "Deze bron is al gekoppeld.")
        # Preserve immutable provider metadata in provenance; visibly flag a changed URL.
        provider = row["provider"] if str(body.url) == row["url"] else "Handmatig"
        db.execute(
            "UPDATE sources SET title=?,url=?,excerpt=?,notes=?,provider=? WHERE id=?",
            (body.title, str(body.url), body.excerpt, body.notes, provider, source_id),
        )
        return require("sources", source_id)

    @app.delete("/api/sources/{source_id}", status_code=204)
    def delete_source(source_id: str):
        require("sources", source_id)
        db.execute("DELETE FROM sources WHERE id=?", (source_id,))

    return app


app = create_app()
