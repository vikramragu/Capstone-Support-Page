"""Scheduled job groups, one per Railway cron service (implementation-plan.md phase 7).

    python -m jobs.scheduled indexer   # every 5 minutes: new questions, trusted answers, explainers -> Qdrant
                                       # (on a fresh Qdrant it first rebuilds every collection from Postgres)
    python -m jobs.scheduled daily     # NAV from AMFI, then the smoke evaluation run (continuous evaluation)
    python -m jobs.scheduled weekly    # expense ratios, Groww facts, pricing, help pages, then the weekly pulse

Each job records its own run in job_runs; a failed job doesn't stop the next one
(architecture.md 8: every job is safe to run twice). The process exits non-zero if any
job failed, so Railway shows the cron run as failed.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable

from desk.guard.logging_filter import setup_logging

log = logging.getLogger("jobs.scheduled")


def _daily() -> list[tuple[str, Callable[[], object]]]:
    from jobs import eval as evaluation
    from jobs import nav

    return [("nav", nav.run), ("eval smoke", lambda: evaluation.main(["--suite", "smoke", "--notes", "daily"]))]


def _weekly() -> list[tuple[str, Callable[[], object]]]:
    from jobs import groww_facts, help_pages, pricing, ter, weekly

    return [
        ("ter", ter.run),
        ("groww_facts", groww_facts.run),  # after ter: checks Groww against AMFI
        ("pricing", pricing.run),
        ("help_pages", help_pages.run),
        ("weekly", lambda: weekly.main([])),  # fetches reviews and runs the indexer first (RQG-05)
    ]


def _indexer() -> list[tuple[str, Callable[[], object]]]:
    from jobs import indexer

    return [("collections", _collections_ready), ("indexer", indexer.run)]


def _collections_ready() -> dict:
    """Create missing Qdrant collections; if the help pages collection is empty (a fresh
    Qdrant, e.g. the first deploy), rebuild everything from Postgres. Admin key only,
    so the backend never needs it."""
    import sqlalchemy as sa

    from desk.db import get_engine
    from desk.db.schema import help_chunks
    from desk.vector import admin_client, ensure_collections
    from jobs import reindex

    client = admin_client()
    created = ensure_collections(client)
    with get_engine().connect() as conn:
        stored = conn.execute(sa.select(sa.func.count()).select_from(help_chunks)).scalar_one()
    if stored and client.count("help_articles").count == 0:
        log.info("help_articles is empty in Qdrant: rebuilding every collection from Postgres")
        return {"created": created, "reindex": reindex.run()}
    return {"created": created}


GROUPS = {"daily": _daily, "weekly": _weekly, "indexer": _indexer}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in GROUPS:
        print(f"usage: python -m jobs.scheduled {{{'|'.join(GROUPS)}}}", file=sys.stderr)
        return 2
    setup_logging()
    failed = []
    for name, fn in GROUPS[args[0]]():
        try:
            out = fn()
            if isinstance(out, int) and out != 0:  # eval returns 1 when a brief check fails
                failed.append(name)
            log.info("%s: done", name)
        except Exception as exc:  # noqa: BLE001  (recorded in job_runs; carry on)
            failed.append(name)
            log.error("%s failed: %s", name, type(exc).__name__)
    if failed:
        log.error("failed: %s", ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
