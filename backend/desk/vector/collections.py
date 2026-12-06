"""Qdrant collections (architecture.md sections 3 and 6).

Qdrant is a rebuildable index: each point id equals the id of its Postgres row,
and the payload carries only what search filters need plus redacted text.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from qdrant_client import QdrantClient, models

from desk.config import get_settings


@dataclass(frozen=True)
class CollectionSpec:
    name: str
    payload_indexes: dict[str, models.PayloadSchemaType] = field(default_factory=dict)


KEYWORD = models.PayloadSchemaType.KEYWORD
INTEGER = models.PayloadSchemaType.INTEGER

COLLECTIONS: tuple[CollectionSpec, ...] = (
    # Groww help and pricing page chunks
    CollectionSpec("help_articles", {"source_tier": KEYWORD, "section": KEYWORD, "kind": KEYWORD}),
    # Approved weekly explainers (canonical sources, searched first)
    CollectionSpec("explainers", {"status": KEYWORD}),
    # Staff-approved replies, reused for repeat questions
    CollectionSpec("trusted_answers", {"scheme_code": INTEGER, "status": KEYWORD}),
    # Redacted investor questions, for grouping repeats; the fund is part of the group key
    CollectionSpec("questions", {"scheme_code": INTEGER, "week_start": KEYWORD}),
)


def admin_client() -> QdrantClient:
    s = get_settings()
    key = s.qdrant_api_key.get_secret_value() if s.qdrant_api_key else None
    return QdrantClient(url=s.qdrant_url, api_key=key, https=s.qdrant_url.startswith("https"))


def read_only_client() -> QdrantClient:
    s = get_settings()
    key = s.qdrant_read_only_api_key.get_secret_value() if s.qdrant_read_only_api_key else None
    return QdrantClient(url=s.qdrant_url, api_key=key, https=s.qdrant_url.startswith("https"))


def ensure_collections(client: QdrantClient, dim: int | None = None) -> list[str]:
    """Create any missing collection and payload index. Safe to run again."""
    dim = dim or get_settings().embedding_dim
    created = []
    for spec in COLLECTIONS:
        if not client.collection_exists(spec.name):
            client.create_collection(
                spec.name,
                vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
            )
            created.append(spec.name)
        else:
            existing = client.get_collection(spec.name).config.params.vectors
            if isinstance(existing, models.VectorParams) and existing.size != dim:
                raise RuntimeError(
                    f"Collection {spec.name} has vector size {existing.size}, expected {dim}. "
                    "Rebuild it from Postgres instead of mixing sizes."
                )
        for field_name, schema in spec.payload_indexes.items():
            client.create_payload_index(spec.name, field_name=field_name, field_schema=schema)
    return created
