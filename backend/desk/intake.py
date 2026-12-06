"""First step for every visitor question: redact, then log, store and index.

The raw text exists only inside ``accept_question``; everything after the first
line sees the redacted text. Phase 3 builds the chat API on top of this.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from desk.clients.embeddings import EmbeddingClient
from desk.clients.vectors import VectorPoint, upsert
from desk.db.schema import questions
from desk.guard.pii import Redacted, redact

log = logging.getLogger("desk.intake")


@dataclass
class AcceptedQuestion:
    id: uuid.UUID
    text: Redacted
    pii_types: list[str]


IST = ZoneInfo("Asia/Kolkata")


def week_start(when: date | datetime) -> date:
    """Monday of the week in IST (weeks run Monday to Sunday, edge case RQG-04)."""
    d = when.astimezone(IST).date() if isinstance(when, datetime) and when.tzinfo else when
    d = d.date() if isinstance(d, datetime) else d
    return d - timedelta(days=d.weekday())


def accept_question(
    raw_text: str,
    *,
    session_id: str,
    engine: sa.Engine,
    embedder: EmbeddingClient | None = None,
    qdrant=None,
    is_tap: bool = False,
    is_eval: bool = False,
) -> AcceptedQuestion:
    result = redact(raw_text)
    del raw_text  # nothing below may touch the raw text
    text = result.text
    pii_types = sorted(result.counts)
    if pii_types:
        log.info("PII redacted from question: %s", pii_types)
    log.info("Question received (session %s): %s", session_id, text)

    with engine.begin() as conn:
        qid = conn.execute(
            sa.insert(questions)
            .values(session_id=session_id, text_redacted=str(text), pii_types=pii_types, is_tap=is_tap, is_eval=is_eval)
            .returning(questions.c.id)
        ).scalar_one()

    # Index for grouping repeats. In production the indexer job does this a few
    # minutes later with the admin key (architecture.md 3); here it is optional.
    if embedder is not None and qdrant is not None and not is_eval:
        vector = embedder.embed([text])[0]
        upsert(
            qdrant,
            "questions",
            [
                VectorPoint(
                    id=qid,
                    vector=vector,
                    text=text,
                    payload={"week_start": week_start(datetime.now(IST)).isoformat(), "is_tap": is_tap},
                )
            ],
        )

    return AcceptedQuestion(id=qid, text=text, pii_types=pii_types)
