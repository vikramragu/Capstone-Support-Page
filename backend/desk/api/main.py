"""FastAPI app. Phase 1 has only the health check; the chat and staff APIs come in
phases 3 to 5.

    uv run uvicorn desk.api.main:app --reload
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from desk.config import get_settings
from desk.db import get_engine
from desk.guard.logging_filter import setup_logging
from desk.vector import COLLECTIONS, read_only_client

setup_logging()
log = logging.getLogger("desk.api")

app = FastAPI(title="Investment Support Desk", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
def health() -> dict:
    """Reports whether Postgres and Qdrant are reachable. Never returns secrets."""
    status = {"postgres": "down", "qdrant": "down"}
    try:
        with get_engine().connect() as conn:
            conn.execute(sa.text("select 1"))
        status["postgres"] = "ok"
    except Exception as exc:  # noqa: BLE001
        log.warning("Postgres health check failed: %s", type(exc).__name__)
    try:
        client = read_only_client()
        missing = [c.name for c in COLLECTIONS if not client.collection_exists(c.name)]
        status["qdrant"] = "ok" if not missing else f"missing collections: {missing}"
    except Exception as exc:  # noqa: BLE001
        log.warning("Qdrant health check failed: %s", type(exc).__name__)
    status["ok"] = status["postgres"] == "ok" and status["qdrant"] == "ok"
    return status
