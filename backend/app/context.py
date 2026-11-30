import json
import sqlite3
from typing import TypedDict

from .models import ClaimSpan

CONTEXT_CONFLICT = (
    "Deze selectie botst met een opgeslagen claim met een ander passagebereik. "
    "De bestaande claim is behouden. Kies andere selectiegrenzen of open de bestaande claim."
)


class ContextConflict(ValueError):
    pass


class ContextSegment(TypedDict):
    id: str
    text: str


def context_segments(conn: sqlite3.Connection, recording_id: str) -> list[ContextSegment]:
    return [
        {"id": row["id"], "text": row["text"]}
        for row in conn.execute(
            "SELECT id,text FROM segments WHERE recording_id=? ORDER BY start, rowid", (recording_id,)
        )
    ]


def claim_spans(row: sqlite3.Row | dict) -> list[ClaimSpan]:
    if row["context_spans"] is not None:
        return [ClaimSpan.model_validate(span) for span in json.loads(row["context_spans"])]
    return [ClaimSpan.model_validate({key: row[key] for key in ClaimSpan.model_fields})]


def quote_for(spans: list[ClaimSpan]) -> str:
    return "\n".join(span.quote for span in spans)


def validate_context(segments: list[ContextSegment], requested: list[ClaimSpan]) -> list[ClaimSpan]:
    positions = {segment["id"]: index for index, segment in enumerate(segments)}
    first = positions.get(requested[0].segment_id)
    if first is None or first + len(requested) > len(segments):
        raise ValueError("Selecteer opeenvolgende passages uit deze opname.")
    spans = []
    for index, (span, segment) in enumerate(
        zip(requested, segments[first : first + len(requested)], strict=True)
    ):
        text = segment["text"]
        if (
            span.segment_id != segment["id"]
            or not 0 <= span.start_char < span.end_char <= len(text)
            or (index > 0 and span.start_char != 0)
            or (index < len(requested) - 1 and span.end_char != len(text))
        ):
            raise ValueError("Selecteer een aaneengesloten tekstbereik uit deze opname.")
        quote = text[span.start_char : span.end_char]
        if quote != span.quote:
            raise ValueError("De selectie komt niet meer overeen met het transcript. Selecteer opnieuw.")
        spans.append(
            ClaimSpan(
                segment_id=segment["id"], start_char=span.start_char, end_char=span.end_char, quote=quote
            )
        )
    quote = quote_for(spans)
    if not quote.strip() or len(quote) > 10000:
        raise ValueError("Selecteer tussen 1 en 10.000 tekens transcripttekst.")
    return spans


def context_is_stale(segments: list[ContextSegment], spans: list[ClaimSpan]) -> bool:
    try:
        validate_context(segments, spans)
    except ValueError:
        return True
    return False


def context_columns(spans: list[ClaimSpan]) -> tuple[str, int, int, str, str | None]:
    first = spans[0]
    serialized = (
        json.dumps([span.model_dump() for span in spans], ensure_ascii=False) if len(spans) > 1 else None
    )
    return first.segment_id, first.start_char, first.end_char, quote_for(spans), serialized


def find_existing_claim(conn: sqlite3.Connection, spans: list[ClaimSpan]) -> str | None:
    # The legacy index finds potential collisions. Only the entire frozen context defines identity.
    row = conn.execute(
        "SELECT * FROM claims WHERE segment_id=? AND start_char=? AND end_char=? AND quote=?",
        context_columns(spans)[:4],
    ).fetchone()
    if row is None:
        return None
    if claim_spans(row) != spans:
        raise ContextConflict(CONTEXT_CONFLICT)
    return row["id"]
