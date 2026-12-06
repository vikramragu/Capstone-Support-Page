"""Shared objects for the API, created once per process."""

from __future__ import annotations

from functools import lru_cache

from desk.agents.pipeline import Desk
from desk.clients import EmbeddingClient, GeminiClient, GroqClient
from desk.db import get_engine
from desk.vector import read_only_client


@lru_cache
def get_desk() -> Desk:
    # The backend uses Qdrant's read-only key; only jobs write (architecture.md 3).
    return Desk(
        engine=get_engine(),
        groq=GroqClient(),
        gemini=GeminiClient(),
        embedder=EmbeddingClient(),
        qdrant=read_only_client(),
    )
