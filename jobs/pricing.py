"""Groww's own charges (stocks, F&O, mutual funds) from its pricing pages.

Exact values go to ``platform_charges`` (one current set per segment; a changed
set replaces the old one, which is kept as history). The same charges, written
as text, are indexed with the help pages so wording questions can find them.
Each segment is all or nothing.

    uv run python -m jobs.pricing
"""

from __future__ import annotations

import sqlalchemy as sa

from desk.clients.embeddings import EmbeddingClient
from desk.db import get_engine
from desk.db.schema import platform_charges
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import JobFailed, PoliteClient, job_run, now
from desk.ingest.help_index import store_article
from desk.ingest.parsers import parse_pricing_page, render_charges
from desk.reference import PRICING_PAGES
from desk.vector import admin_client

TITLES = {"stocks": "Stocks", "futures_and_options": "Futures & Options", "mutual_funds": "Mutual Funds"}


def run(
    engine: sa.Engine | None = None,
    http: PoliteClient | None = None,
    embedder: EmbeddingClient | None = None,
    qdrant=None,
) -> dict:
    engine = engine or get_engine()
    http = http or PoliteClient()
    embedder = embedder or EmbeddingClient()
    qdrant = qdrant or admin_client()
    with job_run(engine, "pricing") as state:
        summary = {}
        for segment, url in PRICING_PAGES.items():
            try:
                r = http.get(url)
                if r.status_code != 200:
                    raise JobFailed(f"HTTP {r.status_code}")
                charges = parse_pricing_page(r.text)
            except Exception as exc:  # noqa: BLE001
                state.problem(f"Pricing page {segment} not read ({type(exc).__name__}: {exc})")
                continue

            new = {(c.name, c.value, c.condition) for c in charges}
            checked = now()
            with engine.begin() as conn:
                t = platform_charges
                current = conn.execute(
                    sa.select(t.c.id, t.c.charge_name, t.c.value_text, t.c.condition).where(
                        t.c.segment == segment, t.c.is_current
                    )
                ).all()
                if {(c.charge_name, c.value_text, c.condition) for c in current} == new:
                    conn.execute(
                        sa.update(t).where(t.c.segment == segment, t.c.is_current).values(last_checked=checked)
                    )
                    result = "unchanged"
                else:
                    conn.execute(sa.update(t).where(t.c.segment == segment, t.c.is_current).values(is_current=False))
                    conn.execute(
                        sa.insert(t),
                        [
                            {"charge_name": c.name, "segment": segment, "value_text": c.value, "condition": c.condition,
                             "source_url": url, "last_checked": checked}
                            for c in charges
                        ],
                    )  # fmt: skip
                    result = "updated" if current else "inserted"
            store_article(
                engine, qdrant, embedder, url=url, title=f"Groww pricing: {TITLES[segment]}",
                body_text=render_charges(TITLES[segment], charges), section="pricing", category=segment, kind="pricing",
            )  # fmt: skip
            summary[segment] = {"charges": len(charges), "result": result}
        state.summary.update(summary)
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
