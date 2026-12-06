"""Groww Help Center pages: a needs-based set (research.md 2D), chunked, embedded
and indexed in Qdrant ``help_articles``.

Chooses pages from Groww's support sitemap by topic (desk.reference), skips
excluded pages, re-embeds only pages whose text changed, and takes pages that
disappeared or were dropped out of Qdrant (edge case DF-14).

    uv run python -m jobs.help_pages
"""

from __future__ import annotations

import re

import sqlalchemy as sa

from desk.clients.embeddings import EmbeddingClient
from desk.db import get_engine
from desk.db.schema import help_articles, source_excluded
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import JobFailed, PoliteClient, job_run
from desk.ingest.help_index import deactivate_articles, store_article
from desk.ingest.parsers import HelpPageEmpty, parse_help_page
from desk.reference import HELP_CATEGORIES, HELP_KEYWORD_CATEGORIES, HELP_KEYWORDS, MAX_HELP_PAGES
from desk.vector import admin_client

SITEMAP_URL = "https://groww.in/support-sitemap.xml"


def choose_pages(sitemap_xml: str, excluded: set[str]) -> list[str]:
    urls = re.findall(r"<loc>(.*?)</loc>", sitemap_xml)
    chosen, extra = [], []
    for url in urls:
        if "/help/" not in url or url in excluded:
            continue
        parts = url.split("/help/", 1)[1].strip("/").split("/")
        if len(parts) != 3:
            continue
        category, slug = "/".join(parts[:2]), parts[2]
        if category in HELP_CATEGORIES:
            chosen.append(url)
        elif category in HELP_KEYWORD_CATEGORIES:
            rank = next((i for i, k in enumerate(HELP_KEYWORDS) if k in slug), None)
            if rank is not None:
                extra.append((rank, len(extra), url))
    # Keyword pages fill the remaining places in topic-priority order (HELP_KEYWORDS),
    # so withdrawal and redemption pages come before the rest.
    return (chosen + [url for _, _, url in sorted(extra)])[:MAX_HELP_PAGES]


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
    with job_run(engine, "help_pages") as state:
        r = http.get(SITEMAP_URL)
        if r.status_code != 200:
            raise JobFailed(f"Groww support sitemap returned HTTP {r.status_code}")
        with engine.connect() as conn:
            excluded = {row.url for row in conn.execute(sa.select(source_excluded.c.url))}
        pages = choose_pages(r.text, excluded)
        if len(pages) < 50:  # far fewer than expected means the sitemap changed
            raise JobFailed(f"only {len(pages)} help pages matched the topics")

        results = {"inserted": 0, "updated": 0, "unchanged": 0}
        gone: list[str] = []
        for url in pages:
            try:
                page = http.get(url)
                if page.status_code == 404:
                    gone.append(url)
                    continue
                if page.status_code != 200:
                    raise JobFailed(f"HTTP {page.status_code}")
                parsed = parse_help_page(page.text)
                section = url.split("/help/", 1)[1].split("/")[0]
                result = store_article(
                    engine, qdrant, embedder, url=url, title=parsed.title, body_text=parsed.body_text,
                    section=section, category=parsed.category, kind="help",
                )  # fmt: skip
                results[result] += 1
            except HelpPageEmpty:
                gone.append(url)
            except Exception as exc:  # noqa: BLE001
                state.problem(f"Help page not stored ({type(exc).__name__}: {exc}): {url}")

        # Pages that disappeared, or are no longer chosen, leave Qdrant.
        with engine.connect() as conn:
            stored = {
                row.url
                for row in conn.execute(
                    sa.select(help_articles.c.url).where(help_articles.c.kind == "help", help_articles.c.active)
                )
            }
        dropped = sorted((stored - set(pages)) | set(gone))
        removed = deactivate_articles(engine, qdrant, dropped)
        state.summary.update(chosen=len(pages), **results, removed=removed, not_found=len(gone))
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
