"""Database access: one engine per process, created from settings."""

from __future__ import annotations

from functools import lru_cache

import sqlalchemy as sa

from desk.config import get_settings
from desk.db.schema import metadata

__all__ = ["get_engine", "metadata"]


@lru_cache
def get_engine() -> sa.Engine:
    return sa.create_engine(get_settings().database_url, pool_pre_ping=True)
