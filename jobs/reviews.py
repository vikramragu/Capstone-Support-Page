"""Groww Play Store reviews, fetched fresh (newest first) for the weekly loop.

Stops at the newest review already stored, or at the start of the seed window on
the first run. Reviewer names and images are never read into the database; review
text passes the PII guard before it is stored. Safe to run again.

    uv run python -m jobs.reviews
"""

from __future__ import annotations

import time
from datetime import UTC, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from desk.db import get_engine
from desk.db.schema import reviews
from desk.guard.logging_filter import setup_logging
from desk.guard.pii import redact_text
from desk.ingest.common import JobFailed, job_run, now

APP_ID = "com.nextbillion.groww"
PAGE_SIZE = 200
MAX_PAGES = 40  # at most 8,000 reviews per run
SEED_DAYS = 28  # first run: the last 4 weeks
PAGE_GAP_SECONDS = 2.0


def _fetch_page(token):
    from google_play_scraper import Sort
    from google_play_scraper import reviews as gp_reviews

    return gp_reviews(APP_ID, lang="en", country="in", sort=Sort.NEWEST, count=PAGE_SIZE, continuation_token=token)


def run(engine: sa.Engine | None = None, fetch_page=_fetch_page, seed_days: int = SEED_DAYS) -> dict:
    engine = engine or get_engine()
    with job_run(engine, "reviews") as state:
        with engine.connect() as conn:
            known = {r.review_id for r in conn.execute(sa.select(reviews.c.review_id))}
        cutoff = now() - timedelta(days=seed_days)
        fetched, stored, token, stop_reason = 0, 0, None, "max_pages"
        batch: list[dict] = []
        for page_no in range(MAX_PAGES):
            if page_no:
                time.sleep(PAGE_GAP_SECONDS)
            items, token = fetch_page(token)
            if not items:
                stop_reason = "no_more_reviews"
                break
            fetched += len(items)
            reached_known = False
            for item in items:
                at = item["at"]
                at = at.replace(tzinfo=UTC) if at.tzinfo is None else at
                if item["reviewId"] in known:
                    # Newest first: everything after the first stored review is older
                    # and was either stored already or left out on purpose.
                    reached_known = True
                    break
                if not known and at < cutoff:
                    continue
                text = str(redact_text((item.get("content") or "").strip()))
                batch.append(
                    {
                        "review_id": item["reviewId"],
                        "content_redacted": text,
                        "score": item.get("score"),
                        "thumbs_up": item.get("thumbsUpCount"),
                        "app_version": item.get("reviewCreatedVersion") or item.get("appVersion"),
                        "review_at": at,
                        "word_count": len(text.split()),
                        "fetched_at": now(),
                    }
                )  # userName and userImage are deliberately not read
            oldest = min(i["at"] for i in items)
            oldest = oldest.replace(tzinfo=UTC) if oldest.tzinfo is None else oldest
            if reached_known:
                stop_reason = "reached_stored_reviews"
                break
            if not known and oldest < cutoff:
                stop_reason = "reached_seed_window"
                break
            if token is None:
                stop_reason = "no_more_pages"
                break

        if fetched == 0:
            raise JobFailed("Play Store returned no reviews")
        with engine.begin() as conn:
            if batch:
                stored = len(
                    conn.execute(
                        insert(reviews)
                        .values(batch)
                        .on_conflict_do_nothing(index_elements=[reviews.c.review_id])
                        .returning(reviews.c.review_id)
                    ).all()
                )
        dates = [b["review_at"] for b in batch]
        state.summary.update(
            fetched=fetched, stored=stored, stop=stop_reason,
            newest=max(dates).isoformat() if dates else None, oldest=min(dates).isoformat() if dates else None,
        )  # fmt: skip
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
