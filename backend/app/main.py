import asyncio
import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .analysis import AnalysisQueue
from .config import Settings
from .db import Database, reserve_analysis
from .models import (
    ClaimContentEdit,
    ClaimCreate,
    ClaimEdit,
    ClaimRecord,
    ClaimStatusEdit,
    HealthView,
    RecordingSummary,
    RecordingView,
    SearchRequest,
    SearchResponse,
    SegmentEdit,
    SegmentView,
    SourceEdit,
    SourceView,
)
from .search import search_sources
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
        app.state.analysis = AnalysisQueue(db, settings)
        try:
            yield
        finally:
            jobs = list(app.state.jobs)
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            await app.state.analysis.close()
            await asyncio.to_thread(app.state.worker.shutdown, wait=True, cancel_futures=True)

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
        with db.connect() as conn:
            conn.execute("BEGIN")
            recording = conn.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
            if recording is None:
                raise HTTPException(404, "Niet gevonden.")
            row = dict(recording)
            row.pop("file_path")
            row["segments"] = [
                dict(segment)
                for segment in conn.execute(
                    "SELECT * FROM segments WHERE recording_id=? ORDER BY start", (recording_id,)
                )
            ]
            segments = {segment["id"]: segment["text"] for segment in row["segments"]}
            claims = []
            for stored_claim in conn.execute(
                "SELECT * FROM claims WHERE recording_id=? ORDER BY rowid", (recording_id,)
            ):
                claim = dict(stored_claim)
                claim["anchor_stale"] = (
                    segments[claim["segment_id"]][claim["start_char"] : claim["end_char"]] != claim["quote"]
                )
                claim["sources"] = [
                    dict(source)
                    for source in conn.execute(
                        "SELECT * FROM sources WHERE claim_id=? ORDER BY rowid", (claim["id"],)
                    )
                ]
                claims.append(claim)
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

        async def finish_upload() -> None:
            reserved = await asyncio.get_running_loop().run_in_executor(
                app.state.worker,
                process_recording,
                db,
                engine,
                recording_id,
                path,
                app.state.analysis.provider,
            )
            if reserved:
                app.state.analysis.schedule(recording_id)

        task = asyncio.create_task(finish_upload())
        app.state.jobs.add(task)
        task.add_done_callback(app.state.jobs.discard)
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

    @app.post(
        "/api/recordings/{recording_id}/claims",
        status_code=201,
        response_model=RecordingView,
        responses={200: {"description": "De exacte selectie is al gekoppeld aan een claim."}},
    )
    def create_claim(recording_id: str, body: ClaimCreate, response: Response):
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM recordings WHERE id=?", (recording_id,)).fetchone() is None:
                raise HTTPException(404, "Niet gevonden.")
            segment = conn.execute("SELECT * FROM segments WHERE id=?", (body.segment_id,)).fetchone()
            if segment is None:
                raise HTTPException(404, "Niet gevonden.")
            if (
                segment["recording_id"] != recording_id
                or segment["text"][body.start_char : body.end_char] != body.quote
                or body.end_char > len(segment["text"])
            ):
                raise HTTPException(
                    422,
                    "Selectie komt niet overeen met het opgeslagen transcript. Vernieuw en selecteer opnieuw.",
                )
            inserted = conn.execute(
                """INSERT INTO claims (id,recording_id,segment_id,start_char,end_char,quote,text,reason,query,origin)
                   VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(segment_id,start_char,end_char,quote) DO NOTHING""",
                (
                    str(uuid4()),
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
            if not inserted.rowcount:
                response.status_code = 200
        return detail(recording_id)

    @app.post("/api/recordings/{recording_id}/suggest", status_code=202, response_model=RecordingView)
    async def suggestions(recording_id: str):
        with db.connect() as conn:
            reserved = reserve_analysis(conn, recording_id, app.state.analysis.provider)
            if not reserved:
                row = conn.execute("SELECT status FROM recordings WHERE id=?", (recording_id,)).fetchone()
                if row is None:
                    raise HTTPException(404, "Niet gevonden.")
                if row["status"] != "ready":
                    raise HTTPException(409, "Het transcript is nog niet beschikbaar.")
        if reserved:
            app.state.analysis.schedule(recording_id)
        return detail(recording_id)

    @app.patch("/api/claims/{claim_id}", response_model=ClaimRecord)
    def edit_claim(claim_id: str, body: ClaimEdit | ClaimContentEdit | ClaimStatusEdit):
        if isinstance(body, ClaimEdit):
            sql = "UPDATE claims SET text=?,reason=?,query=?,notes=?,status=? WHERE id=? RETURNING *"
            params = (body.text, body.reason, body.query, body.notes, body.status, claim_id)
        elif isinstance(body, ClaimStatusEdit):
            sql = "UPDATE claims SET status=? WHERE id=? RETURNING *"
            params = (body.status, claim_id)
        else:
            sql = "UPDATE claims SET text=?,reason=?,query=?,notes=? WHERE id=? RETURNING *"
            params = (body.text, body.reason, body.query, body.notes, claim_id)
        row = db.one(sql, params)
        if row is None:
            raise HTTPException(404, "Niet gevonden.")
        return row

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
