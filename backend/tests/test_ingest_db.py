"""Fact history and the reviews job, against the local Postgres (integration)."""

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from desk.db import get_engine
from desk.db.schema import fund_facts, job_runs, reviews
from desk.ingest.common import upsert_fact
from jobs import reviews as reviews_job

pytestmark = pytest.mark.integration

TEST_SCHEME = 119066  # facts for a test-only fact type, removed afterwards


@pytest.fixture(scope="module")
def engine():
    eng = get_engine()
    try:
        with eng.connect() as c:
            c.execute(sa.text("select 1 from schemes where scheme_code = :c"), {"c": TEST_SCHEME}).one()
    except Exception:
        pytest.skip("Local Postgres with seeded schemes is not running (run jobs.seed)")
    return eng


def test_fact_history_and_flags(engine):
    ft = "test_only_fact"
    try:
        with engine.begin() as c:
            kw = dict(scheme_code=TEST_SCHEME, fact_type=ft, source="groww", source_url="https://example.org/x")
            assert upsert_fact(c, value_text="1%", **kw) == "inserted"
            assert upsert_fact(c, value_text="1%", **kw) == "unchanged"
            c.execute(sa.update(fund_facts).where(fund_facts.c.fact_type == ft).values(status="flagged"))
            assert upsert_fact(c, value_text="1%", **kw) == "unchanged"  # a refresh keeps the flag
            status = c.execute(sa.select(fund_facts.c.status).where(fund_facts.c.fact_type == ft)).scalar_one()
            assert status == "flagged"
            assert upsert_fact(c, value_text="0.5%", **kw) == "updated"
            rows = c.execute(
                sa.select(fund_facts.c.value_text, fund_facts.c.is_current)
                .where(fund_facts.c.fact_type == ft)
                .order_by(fund_facts.c.id)
            ).all()
            assert [(r.value_text, r.is_current) for r in rows] == [("1%", False), ("0.5%", True)]
    finally:
        with engine.begin() as c:
            c.execute(sa.delete(fund_facts).where(fund_facts.c.fact_type == ft))


def test_reviews_job_drops_names_redacts_and_reruns_cleanly(engine):
    t0 = datetime.now(UTC)
    ids = [f"test-review-{i}" for i in range(3)]
    items = [
        {"reviewId": ids[0], "userName": "Ravi Kumar", "userImage": "https://img", "at": t0,
         "content": "Withdrawal stuck, my phone 9876543210, PAN ABCPE1234F", "score": 1, "thumbsUpCount": 4,
         "reviewCreatedVersion": "8.2.3"},
        {"reviewId": ids[1], "userName": "Asha", "userImage": "", "at": t0 - timedelta(days=1),
         "content": "brokerage bahut jayada hai", "score": 2, "thumbsUpCount": 0, "reviewCreatedVersion": None},
        {"reviewId": ids[2], "userName": "Old", "userImage": "", "at": t0 - timedelta(days=60),
         "content": "too old for the seed window", "score": 5, "thumbsUpCount": 0, "reviewCreatedVersion": None},
    ]  # fmt: skip
    pages = [(items, None)]
    reviews_job.PAGE_GAP_SECONDS = 0

    def fake_fetch(token):
        return pages[0]

    with engine.begin() as c:
        c.execute(sa.delete(reviews).where(reviews.c.review_id.in_(ids)))
    try:
        first = reviews_job.run(engine, fetch_page=fake_fetch, seed_days=28)
        with engine.connect() as c:
            stored = {r.review_id: r for r in c.execute(sa.select(reviews).where(reviews.c.review_id.in_(ids)))}
        assert ids[2] not in stored  # the 60-day-old review is outside the window
        row = stored[ids[0]]
        assert "9876543210" not in row.content_redacted and "ABCPE1234F" not in row.content_redacted
        assert "[PHONE]" in row.content_redacted and "[PAN]" in row.content_redacted
        assert "Ravi" not in " ".join(str(v) for v in row._mapping.values())
        assert stored[ids[1]].word_count == 4

        second = reviews_job.run(engine, fetch_page=fake_fetch, seed_days=28)
        assert second["stored"] == 0  # a rerun adds nothing
        assert first["stored"] >= 2
    finally:
        with engine.begin() as c:
            c.execute(sa.delete(reviews).where(reviews.c.review_id.in_(ids)))
            c.execute(
                sa.delete(job_runs).where(job_runs.c.job == "reviews", job_runs.c.summary["fetched"].astext == "3")
            )


def test_reviews_job_reads_past_an_edited_old_review(engine):
    """Phase 7: an old review edited today comes first in Play Store's newest order.
    The job must skip it and keep going, or the days after it are never fetched."""
    t0 = datetime.now(UTC)
    ids = [f"test-edited-{i}" for i in range(3)]

    def item(i, at):
        return {"reviewId": ids[i], "userName": "x", "userImage": "", "at": at, "content": f"review {i} words here",
                "score": 3, "thumbsUpCount": 0, "reviewCreatedVersion": None}  # fmt: skip

    reviews_job.PAGE_GAP_SECONDS = 0
    with engine.begin() as c:
        c.execute(sa.delete(reviews).where(reviews.c.review_id.in_(ids)))
        c.execute(  # stored weeks ago; edited today, so Play Store shows it near the top
            sa.insert(reviews).values(
                review_id=ids[0], content_redacted="old", review_at=t0 - timedelta(days=25), word_count=1, fetched_at=t0
            )  # fmt: skip
        )
    pages = {None: ([item(1, t0), item(0, t0 - timedelta(hours=1))], "p2"),
             "p2": ([item(2, t0 - timedelta(days=3)), item(2, t0 - timedelta(days=40))], None)}  # fmt: skip
    try:
        out = reviews_job.run(engine, fetch_page=lambda tok: pages[tok], seed_days=28)
        with engine.connect() as c:
            stored = {
                r.review_id for r in c.execute(sa.select(reviews.c.review_id).where(reviews.c.review_id.in_(ids)))
            }
        assert {ids[1], ids[2]} <= stored  # the review after the edited one is fetched too
        assert out["stop"] == "reached_window_start"
    finally:
        with engine.begin() as c:
            c.execute(sa.delete(reviews).where(reviews.c.review_id.in_(ids)))
            c.execute(
                sa.delete(job_runs).where(job_runs.c.job == "reviews", job_runs.c.summary["fetched"].astext == "4")
            )
