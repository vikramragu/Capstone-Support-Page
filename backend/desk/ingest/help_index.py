"""Store a help or pricing page in Postgres and index its chunks in Qdrant.

Postgres keeps the page text as published (``body_text``). The chunks that are
embedded and later shown to models pass the PII guard first: Groww's pages are
public, but they can contain support phone numbers or e-mail addresses, and the
model and embedding clients accept only redacted text.
"""

from __future__ import annotations

import logging
import uuid

import sqlalchemy as sa
from qdrant_client import QdrantClient, models

from desk.clients.embeddings import EmbeddingClient
from desk.clients.vectors import VectorPoint, upsert
from desk.db.schema import help_articles, help_chunks
from desk.guard.pii import redact_text
from desk.ingest.common import chunk_words, content_hash, estimate_tokens, now

log = logging.getLogger("desk.ingest.help")
COLLECTION = "help_articles"


def _delete_points(qdrant: QdrantClient, chunk_ids: list[uuid.UUID]) -> None:
    if chunk_ids:
        qdrant.delete(COLLECTION, points_selector=models.PointIdsList(points=[str(c) for c in chunk_ids]), wait=True)


def store_article(
    engine: sa.Engine,
    qdrant: QdrantClient,
    embedder: EmbeddingClient,
    *,
    url: str,
    title: str,
    body_text: str,
    section: str,
    category: str | None,
    kind: str,
    source_priority: int = 100,
) -> str:
    """Returns 'unchanged', 'updated' or 'inserted'. Unchanged pages (same hash)
    only get last_checked refreshed: no new embeddings."""
    digest = content_hash(f"{title}\n{body_text}")
    checked = now()
    with engine.begin() as conn:
        row = conn.execute(
            sa.select(help_articles.c.id, help_articles.c.content_hash, help_articles.c.active).where(
                help_articles.c.url == url
            )
        ).first()
        if row and row.content_hash == digest and row.active:
            conn.execute(
                sa.update(help_articles)
                .where(help_articles.c.id == row.id)
                .values(last_checked=checked, category=category, source_priority=source_priority)
            )
            return "unchanged"

    # New or changed: build chunks and embeddings before touching the database,
    # so a failed embedding call leaves the old version in place.
    pieces = chunk_words(body_text)
    texts = [redact_text(f"{title}\n{p}") for p in pieces]
    vectors = embedder.embed(texts)

    with engine.begin() as conn:
        if row:
            old = [
                r.chunk_id
                for r in conn.execute(sa.select(help_chunks.c.chunk_id).where(help_chunks.c.article_id == row.id))
            ]
            conn.execute(sa.delete(help_chunks).where(help_chunks.c.article_id == row.id))
            conn.execute(
                sa.update(help_articles)
                .where(help_articles.c.id == row.id)
                .values(
                    title=title, section=section, category=category, kind=kind, body_text=body_text,
                    content_hash=digest, source_priority=source_priority, active=True,
                    fetched_at=checked, last_checked=checked,
                )
            )  # fmt: skip
            article_id = row.id
        else:
            old = []
            article_id = conn.execute(
                sa.insert(help_articles)
                .values(
                    url=url, title=title, section=section, category=category, kind=kind, body_text=body_text,
                    content_hash=digest, source_priority=source_priority, fetched_at=checked, last_checked=checked,
                )
                .returning(help_articles.c.id)
            ).scalar_one()  # fmt: skip
        chunk_ids = [uuid.uuid4() for _ in texts]
        if texts:
            conn.execute(
                sa.insert(help_chunks),
                [
                    {"chunk_id": cid, "article_id": article_id, "chunk_index": i, "text": str(t),
                     "token_count": estimate_tokens(t)}
                    for i, (cid, t) in enumerate(zip(chunk_ids, texts, strict=True))
                ],
            )  # fmt: skip
        # Qdrant is written inside the transaction window: if it fails, Postgres rolls back.
        _delete_points(qdrant, old)
        upsert(
            qdrant,
            COLLECTION,
            [
                VectorPoint(
                    id=cid,
                    vector=v,
                    text=t,
                    payload={
                        "article_id": article_id, "url": url, "title": title, "section": section,
                        "category": category, "kind": kind, "source_tier": f"groww_{kind}",
                        "source_priority": source_priority,
                    },
                )
                for cid, v, t in zip(chunk_ids, vectors, texts, strict=True)
            ],
        )  # fmt: skip
    return "updated" if row else "inserted"


def deactivate_articles(engine: sa.Engine, qdrant: QdrantClient, urls: list[str]) -> int:
    """Pages removed (404) or no longer chosen: inactive, and out of Qdrant (DF-14)."""
    if not urls:
        return 0
    with engine.begin() as conn:
        ids = [
            r.id
            for r in conn.execute(
                sa.select(help_articles.c.id).where(help_articles.c.url.in_(urls), help_articles.c.active)
            )
        ]
        if not ids:
            return 0
        chunk_ids = [
            r.chunk_id for r in conn.execute(sa.select(help_chunks.c.chunk_id).where(help_chunks.c.article_id.in_(ids)))
        ]
        conn.execute(sa.delete(help_chunks).where(help_chunks.c.article_id.in_(ids)))
        conn.execute(
            sa.update(help_articles).where(help_articles.c.id.in_(ids)).values(active=False, last_checked=now())
        )
        _delete_points(qdrant, chunk_ids)
    return len(ids)
