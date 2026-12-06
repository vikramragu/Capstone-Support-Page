"""Phase 2 exit check (implementation-plan.md), read from the database.

1. All 20 schemes have a NAV with date (AMFI), an expense ratio with "as on" date
   (AMFI), and exit load and minimum SIP (Groww), each with a source link.
2. Every flagged fact is listed with both values.
3. No reviewer names or PII in reviews.
4. Running a job twice changes nothing: compare ``snapshot()`` before and after.

    uv run python -m jobs.check_phase2
"""

from __future__ import annotations

import hashlib
import json
import sys

import sqlalchemy as sa

from desk.db import get_engine
from desk.db.schema import (
    fact_checks,
    fund_facts,
    help_articles,
    help_chunks,
    nav_latest,
    platform_charges,
    reviews,
    schemes,
    ter_daily,
)
from desk.guard.pii import redact
from desk.reference import SCHEMES

REQUIRED = {
    "expense_ratio_total": "amfi",
    "exit_load": "groww",
    "min_sip": "groww",
}


def coverage(conn) -> list[str]:
    problems = []
    for s in SCHEMES:
        nav = conn.execute(
            sa.select(nav_latest.c.nav, nav_latest.c.nav_date, nav_latest.c.source_url).where(
                nav_latest.c.amfi_code == s.scheme_code
            )
        ).first()
        if not (nav and nav.nav_date and nav.source_url):
            problems.append(f"{s.name}: no AMFI NAV with date and source")
        for fact_type, source in REQUIRED.items():
            f = conn.execute(
                sa.select(
                    fund_facts.c.value_text, fund_facts.c.source, fund_facts.c.source_url, fund_facts.c.as_of
                ).where(
                    fund_facts.c.scheme_code == s.scheme_code,
                    fund_facts.c.fact_type == fact_type,
                    fund_facts.c.is_current,
                )
            ).first()
            if not f or f.source != source or not f.source_url:
                problems.append(f"{s.name}: no {fact_type} from {source} with a source link")
            elif source == "amfi" and not f.as_of:
                problems.append(f"{s.name}: {fact_type} has no 'as on' date")
    return problems


def flagged(conn) -> list[str]:
    rows = conn.execute(
        sa.select(fact_checks).where(fact_checks.c.result != "match", fact_checks.c.resolved_at.is_(None))
    ).all()
    return [
        f"{r.scheme_code} {r.fact_type} ({r.result}, {r.compared_for_date}): "
        f"{r.source_a}={r.value_a!r} vs {r.source_b}={r.value_b!r}"
        for r in rows
    ]


def review_pii(conn) -> list[str]:
    cols = [c.name for c in reviews.columns]
    assert "user_name" not in cols and "user_image" not in cols
    leaks = []
    for r in conn.execute(sa.select(reviews.c.review_id, reviews.c.content_redacted)):
        if redact(r.content_redacted).found_any:
            leaks.append(r.review_id)
    return leaks


def snapshot(conn) -> dict[str, str]:
    """A fingerprint of the data tables, ignoring check times (last_checked etc.)."""
    tables = {
        "schemes": sa.select(schemes).order_by(schemes.c.scheme_code),
        "nav_latest": sa.select(*[c for c in nav_latest.c if c.name != "last_checked"]).order_by(
            nav_latest.c.amfi_code
        ),
        "ter_daily": sa.select(*[c for c in ter_daily.c if c.name != "fetched_at"]).order_by(
            ter_daily.c.scheme_code, ter_daily.c.ter_date, ter_daily.c.plan
        ),
        "fund_facts": sa.select(
            fund_facts.c.scheme_code,
            fund_facts.c.fact_type,
            fund_facts.c.value_text,
            fund_facts.c.as_of,
            fund_facts.c.status,
            fund_facts.c.is_current,
        ).order_by(fund_facts.c.scheme_code, fund_facts.c.fact_type, fund_facts.c.id),  # fmt: skip
        "fact_checks": sa.select(
            fact_checks.c.scheme_code,
            fact_checks.c.fact_type,
            fact_checks.c.compared_for_date,
            fact_checks.c.result,
            fact_checks.c.value_a,
            fact_checks.c.value_b,
        ).order_by(fact_checks.c.id),  # fmt: skip
        "platform_charges": sa.select(
            platform_charges.c.segment,
            platform_charges.c.charge_name,
            platform_charges.c.value_text,
            platform_charges.c.condition,
            platform_charges.c.is_current,
        ).order_by(platform_charges.c.id),  # fmt: skip
        "help_articles": sa.select(help_articles.c.url, help_articles.c.content_hash, help_articles.c.active).order_by(
            help_articles.c.url
        ),
        "help_chunks": sa.select(sa.func.count()).select_from(help_chunks),
        "reviews": sa.select(reviews.c.review_id, reviews.c.content_redacted).order_by(reviews.c.review_id),
    }
    out = {}
    for name, q in tables.items():
        rows = [tuple(str(v) for v in r) for r in conn.execute(q)]
        out[name] = f"{len(rows)} rows, {hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:12]}"
    return out


def main() -> int:
    with get_engine().connect() as conn:
        cov, flags, leaks = coverage(conn), flagged(conn), review_pii(conn)
        n_reviews = conn.execute(sa.select(sa.func.count()).select_from(reviews)).scalar_one()
        print("1. Coverage of the 20 schemes:", "OK" if not cov else "PROBLEMS")
        for p in cov:
            print("   -", p)
        print(f"2. Open flagged facts: {len(flags)}")
        for f in flags:
            print("   -", f)
        print(f"3. Reviews: {n_reviews} stored; PII found in {len(leaks)}; no name or image columns")
        print("4. Snapshot (run a job, run this again, compare):")
        for k, v in snapshot(conn).items():
            print(f"   {k}: {v}")
    return 0 if not cov and not leaks else 1


if __name__ == "__main__":
    sys.exit(main())
