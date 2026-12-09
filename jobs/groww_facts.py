"""Fund facts from the Groww scheme page of each of the 20 schemes.

Stores exit load, minimum SIP and lumpsum, lock-in, benchmark, fund manager, risk
level and objective (source: Groww, cited). Groww's NAV and expense ratio are not
served: they are compared with AMFI's for the same date, and a mismatch flags
AMFI's value until staff confirm it (architecture.md section 5).

Each scheme is handled on its own: a page that can't be read stores nothing for
that scheme, keeps its last values, and is reported (run status "partial"). A
value not refreshed for 14 days is marked stale and not served (edge case DF-08).

    uv run python -m jobs.groww_facts
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import sqlalchemy as sa

from desk.db import get_engine
from desk.db.schema import fact_checks, fund_facts, nav_latest, schemes, ter_daily
from desk.guard.logging_filter import setup_logging
from desk.ingest.common import JobFailed, PoliteClient, job_run, now, upsert_fact
from desk.ingest.parsers import GrowwScheme, parse_groww_scheme
from desk.reference import SCHEMES

STALE_AFTER = timedelta(days=14)
NAV_TOLERANCE = Decimal("0.001")
TER_TOLERANCE = Decimal("0.005")


def _record_check(conn, scheme_code, fact_type, for_date, a_src, a_val, b_src, b_val, result) -> None:
    """Insert a check, or refresh the time of an identical earlier one (so reruns add nothing)."""
    a_txt = None if a_val is None else str(a_val)
    b_txt = None if b_val is None else str(b_val)
    t = fact_checks
    same = conn.execute(
        sa.select(t.c.id).where(
            t.c.scheme_code == scheme_code, t.c.fact_type == fact_type, t.c.compared_for_date == for_date,
            t.c.source_a == a_src, t.c.source_b == b_src, t.c.result == result,
            t.c.value_a.is_not_distinct_from(a_txt), t.c.value_b.is_not_distinct_from(b_txt),
            t.c.resolved_at.is_(None),
        )
    ).first()  # fmt: skip
    if same:
        conn.execute(sa.update(t).where(t.c.id == same.id).values(checked_at=now()))
        return
    conn.execute(
        sa.insert(fact_checks).values(
            scheme_code=scheme_code, fact_type=fact_type, compared_for_date=for_date, source_a=a_src,
            value_a=None if a_val is None else str(a_val), source_b=b_src,
            value_b=None if b_val is None else str(b_val), result=result,
        )
    )  # fmt: skip


def _staff_decision(conn, scheme_code: int, fact_type: str, groww_value: str) -> str | None:
    """A staff decision on an unofficial label (confirmed, hidden or corrected) holds while
    Groww still shows the same value; a new value is flagged again."""
    res = conn.execute(
        sa.select(fact_checks.c.resolution)
        .where(
            fact_checks.c.scheme_code == scheme_code,
            fact_checks.c.fact_type == fact_type,
            fact_checks.c.result == "unofficial_label",
            fact_checks.c.value_a == groww_value,
            fact_checks.c.resolved_at.is_not(None),
        )
        .order_by(fact_checks.c.resolved_at.desc())
        .limit(1)
    ).scalar()
    return res.split(":", 1)[0] if res else None


def _check_against_amfi(conn, g: GrowwScheme) -> dict[str, str]:
    out = {}
    # NAV: compare only when both sources give the same date.
    amfi = conn.execute(
        sa.select(nav_latest.c.nav, nav_latest.c.nav_date).where(nav_latest.c.amfi_code == g.scheme_code)
    ).first()
    if amfi and g.nav is not None and g.nav_date == amfi.nav_date:
        result = "match" if abs(amfi.nav - g.nav) <= NAV_TOLERANCE else "mismatch"
        conn.execute(
            sa.update(nav_latest)
            .where(nav_latest.c.amfi_code == g.scheme_code)
            .values(status="live" if result == "match" else "flagged")
        )
        _record_check(conn, g.scheme_code, "nav", g.nav_date, "amfi", amfi.nav, "groww", g.nav, result)
        out["nav"] = result
    else:
        out["nav"] = "not_compared_different_date"

    # Expense ratio: AMFI's daily value for Groww's "as on" date.
    if g.ter_date and g.ter_total is not None:
        amfi_ter = conn.execute(
            sa.select(ter_daily.c.total, ter_daily.c.base).where(
                ter_daily.c.scheme_code == g.scheme_code,
                ter_daily.c.ter_date == g.ter_date,
                ter_daily.c.plan == "direct",
            )
        ).first()
        if amfi_ter:
            ok_total = abs(amfi_ter.total - g.ter_total) <= TER_TOLERANCE
            ok_base = g.ter_base is None or amfi_ter.base is None or abs(amfi_ter.base - g.ter_base) <= TER_TOLERANCE
            result = "match" if ok_total and ok_base else "mismatch"
            _record_check(
                conn, g.scheme_code, "expense_ratio", g.ter_date,
                "amfi", f"{amfi_ter.base}/{amfi_ter.total}", "groww", f"{g.ter_base}/{g.ter_total}", result,
            )  # fmt: skip
            conn.execute(
                sa.update(fund_facts)
                .where(
                    fund_facts.c.scheme_code == g.scheme_code,
                    fund_facts.c.fact_type.in_(["expense_ratio_total", "expense_ratio_base"]),
                    fund_facts.c.is_current,
                )
                .values(status="live" if result == "match" else "flagged")
            )
            out["expense_ratio"] = result
        else:
            out["expense_ratio"] = "not_compared_no_amfi_row"
    return out


def run(engine: sa.Engine | None = None, http: PoliteClient | None = None) -> dict:
    engine = engine or get_engine()
    http = http or PoliteClient()
    with job_run(engine, "groww_facts") as state:
        ok, failed, checks, facts = [], [], {}, {"inserted": 0, "updated": 0, "unchanged": 0}
        for s in SCHEMES:
            try:
                r = http.get(s.groww_url)
                if r.status_code != 200:
                    raise JobFailed(f"HTTP {r.status_code}")
                g = parse_groww_scheme(r.text, s.scheme_code)
                final_url = str(r.url)
            except Exception as exc:  # noqa: BLE001
                failed.append(s.scheme_code)
                state.problem(f"Groww page for {s.name} ({s.scheme_code}) not read: {exc}")
                with engine.begin() as conn:
                    _record_check(
                        conn, s.scheme_code, "groww_page", date.today(), "groww", None, "groww", None, "unreadable"
                    )
                continue

            with engine.begin() as conn:  # one transaction per scheme
                decided = {f: _staff_decision(conn, s.scheme_code, f, g.facts[f][0]) for f in g.unofficial}
                for fact_type, (text, num, unit) in g.facts.items():
                    if decided.get(fact_type) == "corrected":  # keep the staff correction while Groww is unchanged
                        facts["unchanged"] += 1
                        continue
                    flagged = fact_type in g.unofficial and decided.get(fact_type) != "confirmed"
                    result = upsert_fact(
                        conn, scheme_code=s.scheme_code, fact_type=fact_type, value_text=text, value_num=num,
                        unit=unit, as_of=None, source="groww", source_url=final_url,
                        status="flagged" if flagged else "live",
                    )  # fmt: skip
                    facts[result] += 1
                for fact_type in [f for f in g.unofficial if not decided[f]]:
                    _record_check(
                        conn, s.scheme_code, fact_type, date.today(), "groww", g.facts[fact_type][0],
                        "official", None, "unofficial_label",
                    )  # fmt: skip
                for fact_type in g.missing:  # DF-12: missing field -> not covered, flagged for staff
                    _record_check(
                        conn, s.scheme_code, fact_type, date.today(), "groww", None, "groww", None, "unreadable"
                    )
                    state.problem(f"{s.name}: Groww page has no {fact_type}")
                checks[s.scheme_code] = _check_against_amfi(conn, g)
                if final_url != s.groww_url:
                    conn.execute(
                        sa.update(schemes).where(schemes.c.scheme_code == s.scheme_code).values(groww_url=final_url)
                    )
            ok.append(s.scheme_code)

        # DF-08: values not refreshed for 14 days are no longer served.
        with engine.begin() as conn:
            stale = conn.execute(
                sa.update(fund_facts)
                .where(
                    fund_facts.c.source == "groww",
                    fund_facts.c.is_current,
                    fund_facts.c.status == "live",
                    fund_facts.c.last_checked < now() - STALE_AFTER,
                )
                .values(status="stale")
            ).rowcount

        results = [v for c in checks.values() for v in c.values()]
        state.summary.update(
            schemes_ok=len(ok), schemes_failed=failed, facts=facts, marked_stale=stale,
            checks={k: results.count(k) for k in sorted(set(results))},
            mismatches={code: c for code, c in checks.items() if "mismatch" in c.values()},
        )  # fmt: skip
    return state.summary


if __name__ == "__main__":
    setup_logging()
    run()
