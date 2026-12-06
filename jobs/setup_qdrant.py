"""Create the Qdrant collections and payload indexes. Safe to run again.

uv run python -m jobs.setup_qdrant
"""

from __future__ import annotations

import logging

from desk.config import get_settings
from desk.guard.logging_filter import setup_logging
from desk.vector import COLLECTIONS, admin_client, ensure_collections

log = logging.getLogger("jobs.setup_qdrant")


def main() -> None:
    setup_logging()
    client = admin_client()
    created = ensure_collections(client)
    dim = get_settings().embedding_dim
    log.info("Collections created: %s", created or "none (all existed)")
    for spec in COLLECTIONS:
        info = client.get_collection(spec.name)
        log.info(
            "%s: size=%s distance=%s indexes=%s",
            spec.name,
            info.config.params.vectors.size,
            info.config.params.vectors.distance.value,
            sorted(info.payload_schema),
        )
    assert all(client.get_collection(s.name).config.params.vectors.size == dim for s in COLLECTIONS)


if __name__ == "__main__":
    main()
