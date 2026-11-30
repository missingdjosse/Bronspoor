import asyncio
import logging
from uuid import uuid4

import httpx

from .config import Settings
from .db import Database
from .models import AnalysisProvider, Suggestion
from .suggestions import claim_key, suggest

logger = logging.getLogger(__name__)


class AnalysisQueue:
    """One analysis at a time in the app's single backend process."""

    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        self.provider: AnalysisProvider = "ollama" if settings.ollama_model else "heuristic"
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()

    def schedule(self, recording_id: str) -> None:
        task = asyncio.create_task(self.run(recording_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def fail(self, recording_id: str, message: str) -> None:
        self.db.execute(
            "UPDATE recordings SET analysis_status='failed', analysis_error=? "
            "WHERE id=? AND analysis_status IN ('queued','running')",
            (message, recording_id),
        )

    async def run(self, recording_id: str) -> None:
        try:
            async with self._lock:
                with self.db.connect() as conn:
                    started = conn.execute(
                        "UPDATE recordings SET analysis_status='running' "
                        "WHERE id=? AND status='ready' AND analysis_status='queued'",
                        (recording_id,),
                    ).rowcount
                    if not started:
                        return
                    segments = [
                        dict(row)
                        for row in conn.execute(
                            "SELECT id,text FROM segments WHERE recording_id=? ORDER BY start",
                            (recording_id,),
                        )
                    ]
                provider, proposals = await suggest(self.settings, segments)
                self.store(recording_id, segments, provider, proposals)
        except asyncio.CancelledError:
            self.fail(recording_id, "De analyse is onderbroken doordat de server stopte. Probeer opnieuw.")
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Suggestion provider failed (%s)", type(exc).__name__)
            self.fail(recording_id, "Claimsuggesties niet beschikbaar. Probeer opnieuw of markeer zelf.")
        except Exception:
            logger.exception("Unexpected analysis error for %s", recording_id)
            self.fail(recording_id, "De analyse kon niet worden opgeslagen. Probeer opnieuw.")

    def store(
        self, recording_id: str, segments: list[dict[str, str]], provider: str, proposals: list[Suggestion]
    ) -> None:
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            recording = conn.execute(
                "SELECT analysis_status FROM recordings WHERE id=?", (recording_id,)
            ).fetchone()
            if recording is None or recording["analysis_status"] != "running":
                return
            current = {
                row["id"]: row["text"]
                for row in conn.execute("SELECT id,text FROM segments WHERE recording_id=?", (recording_id,))
            }
            if current != {segment["id"]: segment["text"] for segment in segments}:
                conn.execute(
                    "UPDATE recordings SET analysis_status='failed', analysis_error=? WHERE id=?",
                    ("Het transcript is ondertussen gewijzigd. Probeer de analyse opnieuw.", recording_id),
                )
                return
            existing_keys = {
                claim_key(row["text"])
                for row in conn.execute("SELECT text FROM claims WHERE recording_id=?", (recording_id,))
            }
            for proposal in proposals:
                statement = proposal.statement or proposal.quote
                key = claim_key(statement)
                if key in existing_keys:
                    continue
                start = current[proposal.segment_id].index(proposal.quote)
                inserted = conn.execute(
                    """INSERT OR IGNORE INTO claims
                       (id,recording_id,segment_id,start_char,end_char,quote,text,reason,query,origin,claim_type)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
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
            conn.execute(
                "UPDATE recordings SET analysis_status='completed', analysis_provider=?, analysis_error=NULL "
                "WHERE id=?",
                (provider, recording_id),
            )
