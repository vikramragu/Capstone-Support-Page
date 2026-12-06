"""Qdrant indexer (runs every few minutes, admin key): adds new questions, active
trusted answers and approved explainers from Postgres to Qdrant, and removes
trusted answers and explainers that went stale or were rejected.

Evaluation traffic is never indexed (edge case RQ-08).

    uv run python -m jobs.indexer
"""

from __future__ import annotations

import sqlalchemy as sa
from qdrant_client import models

from desk.clients.embeddings import EmbeddingClient
from desk.clients.vectors import VectorPoint, upsert
from desk.db import get_engine
from desk.db.schema import explainers, questions, trusted_answers
from desk.guard.logging_filter import setup_logging
from desk.guard.pii import redact_text
from desk.ingest.common import job_run, now
from desk.intake import week_start

BATCH = 100


def _index(conn, qdrant, embedder, table, collection, rows, text_of, payload_of) -> int:
    rows = list(rows)
    if not rows:
        return 0
    texts = [redact_text(text_of(r)) for r in rows]
    vectors = embedder.embed(texts)
    upsert(
        qdrant,
        collection,
        [
            VectorPoint(id=r.id, vector=v, text=t, payload=payload_of(r))
            for r, v, t in zip(rows, vectors, texts, strict=True)
        ],
    )
    conn.execute(sa.update(table).where(table.c.id.in_([r.id for r in rows])).values(indexed_at=now()))
    return len(rows)


def _remove(conn, qdrant, table, collection, where) -> int:
    ids = [r.id for r in conn.execute(sa.select(table.c.id).where(where, table.c.indexed_at.is_not(None)))]
    if ids:
        qdrant.delete(collection, points_selector=models.PointIdsList(points=ids), wait=True)
        conn.execute(sa.update(table).where(table.c.id.in_(ids)).values(indexed_at=None))
    return len(ids)


def run(engine: sa.Engine | None = None, embedder: EmbeddingClient | None = None, qdrant=None) -> dict:
    from desk.vector import admin_client

    engine = engine or get_engine()
    embedder = embedder or EmbeddingClient()
    qdrant = qdrant or admin_client()
    with job_run(engine, "indexer") as state:
        with engine.begin() as conn:
            q = conn.execute(
                sa.select(questions).where(questions.c.indexed_at.is_(None), ~questions.c.is_eval).limit(BATCH)
            ).all()
            n_q = _index(
                conn, qdrant, embedder, questions, "questions", q,
                lambda r: r.text_redacted,
                lambda r: {"scheme_code": r.scheme_code, "week_start": week_start(r.created_at.date()).isoformat(),
                           "is_tap": r.is_tap},
            )  # fmt: skip
            ta = conn.execute(
                sa.select(trusted_answers)
                .where(trusted_answers.c.indexed_at.is_(None), trusted_answers.c.status == "active")
                .limit(BATCH)
            ).all()
            n_ta = _index(
                conn, qdrant, embedder, trusted_answers, "trusted_answers", ta,
                lambda r: f"{r.question_text}\n{r.answer_text}",
                lambda r: {"scheme_code": r.scheme_code, "status": r.status, "citation_url": r.citation_url},
            )  # fmt: skip
            ex = conn.execute(
                sa.select(explainers)
                .where(explainers.c.indexed_at.is_(None), explainers.c.status == "approved")
                .limit(BATCH)
            ).all()
            n_ex = _index(
                conn, qdrant, embedder, explainers, "explainers", ex,
                lambda r: r.topic + "\n" + "\n".join(str(b) for b in r.bullets),
                lambda r: {"status": r.status, "links": list(r.links), "week_start": r.week_start.isoformat()},
            )  # fmt: skip
            removed = _remove(conn, qdrant, trusted_answers, "trusted_answers", trusted_answers.c.status != "active")
            removed += _remove(conn, qdrant, explainers, "explainers", explainers.c.status != "approved")
        state.summary.update(questions=n_q, trusted_answers=n_ta, explainers=n_ex, removed=removed)
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
