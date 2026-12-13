"""Rebuild every Qdrant collection from Postgres (a fresh Qdrant, e.g. after copying the
database to Railway in phase 7). Safe to run twice: points are written by id.

    python -m jobs.reindex

- help_articles: every chunk of every active help and pricing page, re-embedded.
- questions: indexed questions keep their existing group (nothing is counted again).
- trusted answers and explainers: marked for the indexer, which then adds the active ones.
"""

from __future__ import annotations

import logging

import sqlalchemy as sa

from desk.clients.embeddings import EmbeddingClient
from desk.clients.vectors import VectorPoint, upsert
from desk.db import get_engine
from desk.db.schema import explainers, help_articles, help_chunks, questions, replies, trusted_answers
from desk.guard.logging_filter import setup_logging
from desk.guard.pii import redact_text
from desk.ingest.common import job_run
from desk.intake import week_start
from desk.vector import admin_client, ensure_collections
from jobs import indexer

log = logging.getLogger("jobs.reindex")
BATCH = 64


def _help(engine, qdrant, embedder) -> int:
    with engine.connect() as conn:
        rows = conn.execute(
            sa.select(
                help_chunks.c.chunk_id,
                help_chunks.c.text,
                help_articles.c.id.label("article_id"),
                help_articles.c.url,
                help_articles.c.title,
                help_articles.c.section,
                help_articles.c.category,
                help_articles.c.kind,
                help_articles.c.source_priority,
            )
            .join(help_articles, help_articles.c.id == help_chunks.c.article_id)
            .where(help_articles.c.active)
        ).all()
    for i in range(0, len(rows), BATCH):
        part = rows[i : i + BATCH]
        texts = [redact_text(r.text) for r in part]  # stored chunks are already redacted
        vectors = embedder.embed(texts)
        upsert(
            qdrant,
            "help_articles",
            [
                VectorPoint(
                    id=r.chunk_id,
                    vector=v,
                    text=t,
                    payload={
                        "article_id": r.article_id, "url": r.url, "title": r.title, "section": r.section,
                        "category": r.category, "kind": r.kind, "source_tier": f"groww_{r.kind}",
                        "source_priority": r.source_priority,
                    },
                )
                for r, v, t in zip(part, vectors, texts, strict=True)
            ],
        )  # fmt: skip
    return len(rows)


def _questions(engine, qdrant, embedder) -> int:
    """Already-indexed questions, with the group they already belong to."""
    with engine.connect() as conn:
        rows = conn.execute(sa.select(questions).where(questions.c.indexed_at.is_not(None), ~questions.c.is_eval)).all()
        queries = {
            r.question_id: r.q
            for r in conn.execute(
                sa.select(
                    replies.c.question_id, replies.c.routing_note["route"]["search_query"].astext.label("q")
                ).where(replies.c.question_id.in_([r.id for r in rows]))
            )
            if r.q
        }
    for i in range(0, len(rows), BATCH):
        part = rows[i : i + BATCH]
        vectors = embedder.embed([redact_text(queries.get(r.id) or r.text_redacted) for r in part])
        upsert(
            qdrant,
            "questions",
            [
                VectorPoint(
                    id=r.id,
                    vector=v,
                    text=redact_text(r.text_redacted),
                    payload={"scheme_code": r.scheme_code, "week_start": week_start(r.created_at).isoformat(),
                             "is_tap": r.is_tap, "group_id": r.group_id},
                )
                for r, v in zip(part, vectors, strict=True)
            ],
        )  # fmt: skip
    return len(rows)


def run(engine=None, qdrant=None, embedder=None) -> dict:
    engine = engine or get_engine()
    qdrant = qdrant or admin_client()
    embedder = embedder or EmbeddingClient()
    with job_run(engine, "reindex") as state:
        state.summary["created_collections"] = ensure_collections(qdrant)
        state.summary["help_chunks"] = _help(engine, qdrant, embedder)
        state.summary["questions"] = _questions(engine, qdrant, embedder)
        with engine.begin() as conn:
            conn.execute(sa.update(trusted_answers).values(indexed_at=None))
            conn.execute(sa.update(explainers).values(indexed_at=None))
        state.summary["indexer"] = indexer.run(engine, embedder, qdrant)
    return state.summary


if __name__ == "__main__":
    setup_logging()
    log.info("reindex: %s", run())
