"""Qdrant writes and searches. Any text in a payload must be redacted."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient, models

from desk.clients.base import require_redacted
from desk.guard.pii import Redacted

TEXT_FIELD = "text"


@dataclass
class VectorPoint:
    id: uuid.UUID | int
    vector: list[float]
    text: Redacted
    payload: dict[str, Any]


def upsert(client: QdrantClient, collection: str, points: list[VectorPoint]) -> None:
    """Write points. Only jobs (admin key) can do this; the backend's key is read-only."""
    structs = []
    for p in points:
        # The indexed text must pass the PII guard. Other payload fields are our own
        # metadata (ids, URLs, titles of public pages), never visitor text.
        text = require_redacted(p.text, "point text")
        if TEXT_FIELD in p.payload:
            raise ValueError(f"payload must not set {TEXT_FIELD!r}; pass it as VectorPoint.text")
        structs.append(
            models.PointStruct(
                id=str(p.id) if isinstance(p.id, uuid.UUID) else p.id,
                vector=p.vector,
                payload={**p.payload, TEXT_FIELD: str(text)},
            )
        )
    client.upsert(collection, points=structs, wait=True)


def search(
    client: QdrantClient,
    collection: str,
    vector: list[float],
    limit: int = 5,
    query_filter: models.Filter | None = None,
    score_threshold: float | None = None,
) -> list[models.ScoredPoint]:
    return client.query_points(
        collection,
        query=vector,
        limit=limit,
        query_filter=query_filter,
        score_threshold=score_threshold,
        with_payload=True,
    ).points
