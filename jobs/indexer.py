"""Qdrant indexer (runs every few minutes, admin key): adds new questions, active
trusted answers and approved explainers from Postgres to Qdrant, and removes
trusted answers and explainers that went stale or were rejected.

Evaluation traffic is never indexed (edge case RQ-08).

    uv run python -m jobs.indexer
"""

from __future__ import annotations

import sqlalchemy as sa
from qdrant_client import models

from desk.agents.pipeline import SPLIT_MARKER
from desk.clients.embeddings import EmbeddingClient
from desk.clients.vectors import VectorPoint, search, upsert
from desk.config import get_settings
from desk.db import get_engine
from desk.db.schema import explainers, question_groups, questions, replies, trusted_answers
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


def _index_questions(conn, qdrant, embedder, rows) -> tuple[int, int]:
    """Index new questions and group repeats (architecture.md 6; edge cases RQG-01 to RQG-04).

    A question joins the most similar group of the same week and the same fund
    (score >= question_group_threshold), or starts a new group. A group counts
    each chat session once, and suggested-question taps never count (FE-12).
    """
    rows = [r for r in rows if r.text_redacted != SPLIT_MARKER]
    if not rows:
        return 0, 0
    threshold = get_settings().question_group_threshold
    # Group on the orchestrator's plain-English search query when there is one: rewordings
    # and Hinglish map to the same query (similarity 1.0 in tests), while different
    # questions stay apart ("start a SIP" vs "cancel SIP": 0.79). Fallback: the question text.
    queries = {
        r.question_id: r.q
        for r in conn.execute(
            sa.select(replies.c.question_id, replies.c.routing_note["route"]["search_query"].astext.label("q")).where(
                replies.c.question_id.in_([r.id for r in rows])
            )
        )
        if r.q
    }
    texts = [queries.get(r.id) or r.text_redacted for r in rows]
    vectors = embedder.embed([redact_text(t) for t in texts])
    grouped = 0
    for r, vector in zip(rows, vectors, strict=True):
        week = week_start(r.created_at)
        group_id = None
        if not r.is_tap:
            scheme_cond = (
                models.FieldCondition(key="scheme_code", match=models.MatchValue(value=r.scheme_code))
                if r.scheme_code is not None
                else models.IsNullCondition(is_null=models.PayloadField(key="scheme_code"))
            )
            flt = models.Filter(
                must=[
                    models.FieldCondition(key="week_start", match=models.MatchValue(value=week.isoformat())),
                    scheme_cond,
                ],
                must_not=[models.IsNullCondition(is_null=models.PayloadField(key="group_id"))],
            )
            hits = search(qdrant, "questions", vector, limit=1, query_filter=flt, score_threshold=threshold)
            if hits:
                group_id = hits[0].payload["group_id"]
            else:
                group_id = conn.execute(
                    sa.insert(question_groups)
                    .values(week_start=week, scheme_code=r.scheme_code, canonical_text=r.text_redacted, count=0)
                    .returning(question_groups.c.id)
                ).scalar_one()
            same_session = conn.execute(
                sa.select(questions.c.id).where(
                    questions.c.group_id == group_id, questions.c.session_id == r.session_id, questions.c.id != r.id
                )
            ).first()
            if not same_session:
                conn.execute(
                    sa.update(question_groups)
                    .where(question_groups.c.id == group_id)
                    .values(count=question_groups.c.count + 1)
                )
            grouped += 1
        upsert(
            qdrant,
            "questions",
            [
                VectorPoint(
                    id=r.id,
                    vector=vector,
                    text=redact_text(r.text_redacted),
                    payload={"scheme_code": r.scheme_code, "week_start": week.isoformat(), "is_tap": r.is_tap,
                             "group_id": group_id},
                )
            ],
        )  # fmt: skip
        conn.execute(sa.update(questions).where(questions.c.id == r.id).values(group_id=group_id, indexed_at=now()))
    return len(rows), grouped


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
            n_q, grouped = _index_questions(conn, qdrant, embedder, q)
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
        state.summary.update(questions=n_q, grouped=grouped, trusted_answers=n_ta, explainers=n_ex, removed=removed)
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
