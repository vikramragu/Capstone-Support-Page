"""Staff screens beyond the queue and approvals (problem-statement.md 5 and 8):
sources panel, explainers view, flagged fund facts, suggested questions and the gap log.

Every endpoint needs the staff token. Text shown here is redacted at intake; the
frontend renders it as plain text (AC-06).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlparse

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from desk.api.auth import require_approver, require_staff
from desk.db import get_engine
from desk.db.schema import (
    explainers,
    fact_checks,
    fund_facts,
    gap_log,
    help_articles,
    nav_latest,
    platform_charges,
    question_groups,
    questions,
    replies,
    schemes,
    source_excluded,
    suggested_questions,
    trusted_answers,
)
from desk.guard.pii import redact
from desk.ingest.common import upsert_fact
from desk.intake import IST, week_start

router = APIRouter(prefix="/staff", tags=["staff"], dependencies=[Depends(require_staff)])

CATEGORIES = ("fund_facts", "how_to", "charges")
SHOWN_INTENTS = ("fund_fact", "how_to", "groww_charges", "account_specific")  # FE-11: never advice or out of scope


def _iso(v):
    return v.isoformat() if v is not None else None


# --- sources panel ------------------------------------------------------------------


@router.get("/sources")
def sources(scheme_code: int | None = None) -> dict:
    """Where every fund fact comes from, with its status and last-checked date."""
    with get_engine().connect() as conn:
        fq = (
            sa.select(fund_facts, schemes.c.name.label("scheme"))
            .join(schemes, schemes.c.scheme_code == fund_facts.c.scheme_code)
            .where(fund_facts.c.is_current)
            .order_by(schemes.c.name, fund_facts.c.fact_type)
        )
        nq = (
            sa.select(nav_latest, schemes.c.name.label("scheme"))
            .join(schemes, schemes.c.scheme_code == nav_latest.c.scheme_code)
            .order_by(schemes.c.name, nav_latest.c.plan, nav_latest.c.option)
        )
        if scheme_code is not None:
            fq = fq.where(fund_facts.c.scheme_code == scheme_code)
            nq = nq.where(nav_latest.c.scheme_code == scheme_code)
        facts = conn.execute(fq).all()
        navs = conn.execute(nq).all()
        charges = conn.execute(
            sa.select(platform_charges).where(platform_charges.c.is_current).order_by(platform_charges.c.segment)
        ).all()
        excluded = conn.execute(sa.select(source_excluded).order_by(source_excluded.c.url)).all()
        help_count = conn.execute(
            sa.select(help_articles.c.kind, sa.func.count(), sa.func.max(help_articles.c.last_checked))
            .where(help_articles.c.active)
            .group_by(help_articles.c.kind)
        ).all()
    return {
        "fund_facts": [
            {
                "id": f.id,
                "scheme_code": f.scheme_code,
                "scheme": f.scheme,
                "fact": f.fact_type,
                "value": f.value_text,
                "as_of": _iso(f.as_of),
                "source": f.source,
                "source_url": f.source_url,
                "last_checked": _iso(f.last_checked),
                "status": f.status,
            }
            for f in facts
        ],
        "nav": [
            {
                "scheme_code": n.scheme_code,
                "scheme": n.scheme,
                "plan": n.plan,
                "option": n.option,
                "nav": str(n.nav),
                "nav_date": _iso(n.nav_date),
                "source_url": n.source_url,
                "last_checked": _iso(n.last_checked),
                "status": n.status,
            }
            for n in navs
        ],
        "platform_charges": [
            {
                "id": c.id,
                "segment": c.segment,
                "charge": c.charge_name,
                "value": c.value_text,
                "condition": c.condition,
                "source_url": c.source_url,
                "last_checked": _iso(c.last_checked),
            }
            for c in charges
        ],
        "help_pages": [{"kind": k, "count": n, "last_checked": _iso(t)} for k, n, t in help_count],
        "excluded_pages": [{"url": e.url, "reason": e.reason} for e in excluded],
    }


# --- explainers ---------------------------------------------------------------------


@router.get("/explainers")
def list_explainers(
    status: str = Query("approved", pattern="^(approved|pending_approval|rejected|stale|all)$"),
) -> list:
    """status=approved lists the explainers the chat is currently reusing."""
    q = sa.select(explainers).order_by(explainers.c.week_start.desc(), explainers.c.id.desc())
    if status != "all":
        q = q.where(explainers.c.status == status)
    with get_engine().connect() as conn:
        rows = conn.execute(q.limit(100)).all()
    return [
        {
            "id": r.id,
            "week_start": _iso(r.week_start),
            "title": r.topic,
            "bullets": r.bullets,
            "links": r.links,
            "status": r.status,
            "approved_at": _iso(r.approved_at),
            "in_search": r.indexed_at is not None,
        }
        for r in rows
    ]


# --- flagged fund facts -------------------------------------------------------------


@router.get("/flagged-facts")
def flagged_facts(resolved: bool = False) -> list:
    """Cross-check problems, the latest per fund and fact, with both values: open ones,
    or (resolved=true) the decisions staff made."""
    done = fact_checks.c.resolved_at.is_not(None) if resolved else fact_checks.c.resolved_at.is_(None)
    latest = (
        sa.select(fact_checks.c.id)
        .where(fact_checks.c.result != "match", done)
        .distinct(fact_checks.c.scheme_code, fact_checks.c.fact_type)
        .order_by(fact_checks.c.scheme_code, fact_checks.c.fact_type, fact_checks.c.checked_at.desc())
    )
    with get_engine().connect() as conn:
        rows = conn.execute(
            sa.select(fact_checks, schemes.c.name.label("scheme"))
            .join(schemes, schemes.c.scheme_code == fact_checks.c.scheme_code)
            .where(fact_checks.c.id.in_(latest))
            .order_by(fact_checks.c.checked_at.desc())
        ).all()
        current = {
            (f.scheme_code, f.fact_type): f
            for f in conn.execute(sa.select(fund_facts).where(fund_facts.c.is_current)).all()
        }
    out = []
    for r in rows:
        f = current.get((r.scheme_code, r.fact_type))
        out.append(
            {
                "id": r.id,
                "scheme_code": r.scheme_code,
                "scheme": r.scheme,
                "fact": r.fact_type,
                "problem": r.result,
                "for_date": _iso(r.compared_for_date),
                "values": [{"source": r.source_a, "value": r.value_a}, {"source": r.source_b, "value": r.value_b}],
                "served_value": f.value_text if f else None,
                "served_status": f.status if f else None,
                "source_url": f.source_url if f else None,
                "checked_at": _iso(r.checked_at),
                "resolution": r.resolution,
                "resolved_at": _iso(r.resolved_at),
            }
        )
    return out


class Resolve(BaseModel):
    action: Literal["confirm", "hide", "correct"]
    value: str | None = Field(None, max_length=500)
    source_url: str | None = Field(None, max_length=500)


CORRECTION_SOURCES = {"amfiindia.com": "amfi", "groww.in": "groww"}  # fund_facts.source


def _correction_source(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https":
        return None
    for domain, name in CORRECTION_SOURCES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


@router.post("/flagged-facts/{check_id}/resolve", dependencies=[Depends(require_approver)])
def resolve_flag(check_id: int, body: Resolve) -> dict:
    """confirm: serve the current value. hide: keep it unserved ("not covered").
    correct: serve a staff-entered value, which must cite an AMFI or Groww page.
    The facts job keeps the decision while the source shows the same value."""
    now = datetime.now(UTC)
    with get_engine().begin() as conn:
        chk = conn.execute(sa.select(fact_checks).where(fact_checks.c.id == check_id).with_for_update()).first()
        if chk is None:
            raise HTTPException(404, "Flag not found")
        if chk.resolved_at is not None:
            raise HTTPException(409, f"This flag is already resolved ({chk.resolution})")
        fact = conn.execute(
            sa.select(fund_facts).where(
                fund_facts.c.scheme_code == chk.scheme_code,
                fund_facts.c.fact_type == chk.fact_type,
                fund_facts.c.is_current,
            )
        ).first()
        if body.action == "correct":
            value = (body.value or "").strip()
            src = _correction_source(body.source_url or "")
            if not value or src is None:
                raise HTTPException(422, "A correction needs a value and an https link on amfiindia.com or groww.in")
            if redact(value).found_any:
                raise HTTPException(422, "The value contains personal data")
            upsert_fact(
                conn, scheme_code=chk.scheme_code, fact_type=chk.fact_type, value_text=value,
                source=src, source_url=body.source_url, status="live",
            )  # fmt: skip
            resolution = f"corrected: {value}"
        elif fact is None:
            raise HTTPException(409, "There is no stored value for this fact; use correct")
        elif body.action == "confirm":
            conn.execute(sa.update(fund_facts).where(fund_facts.c.id == fact.id).values(status="live"))
            resolution = f"confirmed: {fact.value_text}"
        else:
            conn.execute(sa.update(fund_facts).where(fund_facts.c.id == fact.id).values(status="flagged"))
            resolution = f"hidden: {fact.value_text}"
        # Resolves every open flag for this fund and fact, not only the latest one.
        conn.execute(
            sa.update(fact_checks)
            .where(
                fact_checks.c.scheme_code == chk.scheme_code,
                fact_checks.c.fact_type == chk.fact_type,
                fact_checks.c.resolved_at.is_(None),
            )
            .values(resolved_at=now, resolution=resolution)
        )
    return {"id": check_id, "resolution": resolution}


# --- suggested questions ------------------------------------------------------------


class Suggestion(BaseModel):
    text: str = Field(min_length=5, max_length=200)
    category: Literal["fund_facts", "how_to", "charges"]


class SuggestionPatch(BaseModel):
    text: str | None = Field(None, min_length=5, max_length=200)
    category: Literal["fund_facts", "how_to", "charges"] | None = None
    active: bool | None = None


class Order(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)


def _suggestion_out(r) -> dict:
    return {"id": r.id, "text": r.text, "category": r.category, "sort_order": r.sort_order, "active": r.active}


def _clean_suggestion(text: str) -> str:
    text = " ".join(text.split())
    if redact(text).found_any:
        raise HTTPException(422, "A suggested question can't contain personal data")
    return text


@router.get("/suggestions")
def list_suggestions() -> list:
    with get_engine().connect() as conn:
        rows = conn.execute(
            sa.select(suggested_questions).order_by(suggested_questions.c.sort_order, suggested_questions.c.id)
        ).all()
    return [_suggestion_out(r) for r in rows]


@router.post("/suggestions", status_code=201, dependencies=[Depends(require_approver)])
def add_suggestion(body: Suggestion) -> dict:
    text = _clean_suggestion(body.text)
    with get_engine().begin() as conn:
        last = conn.execute(sa.select(sa.func.coalesce(sa.func.max(suggested_questions.c.sort_order), -1))).scalar()
        row = conn.execute(
            sa.insert(suggested_questions)
            .values(text=text, category=body.category, sort_order=last + 1)
            .returning(*suggested_questions.c)
        ).one()
    return _suggestion_out(row)


@router.patch("/suggestions/{suggestion_id}", dependencies=[Depends(require_approver)])
def edit_suggestion(suggestion_id: int, body: SuggestionPatch) -> dict:
    values = body.model_dump(exclude_none=True)
    if "text" in values:
        values["text"] = _clean_suggestion(values["text"])
    if not values:
        raise HTTPException(422, "Nothing to change")
    with get_engine().begin() as conn:
        row = conn.execute(
            sa.update(suggested_questions)
            .where(suggested_questions.c.id == suggestion_id)
            .values(**values)
            .returning(*suggested_questions.c)
        ).first()
    if row is None:
        raise HTTPException(404, "Suggestion not found")
    return _suggestion_out(row)


@router.post("/suggestions/order", dependencies=[Depends(require_approver)])
def reorder_suggestions(body: Order) -> list:
    """The full list of ids in the new order (hidden ones included)."""
    with get_engine().begin() as conn:
        ids = {r.id for r in conn.execute(sa.select(suggested_questions.c.id))}
        if set(body.ids) != ids or len(body.ids) != len(ids):
            raise HTTPException(422, "Send every suggestion id exactly once")
        for i, sid in enumerate(body.ids):
            conn.execute(sa.update(suggested_questions).where(suggested_questions.c.id == sid).values(sort_order=i))
    return list_suggestions()


# --- gap log ------------------------------------------------------------------------


class GapReview(BaseModel):
    action: str = Field(min_length=1, max_length=300)  # e.g. "add help page ...", "out of scope"


@router.get("/gaps")
def list_gaps(reviewed: bool = False, include_eval: bool = False) -> list:
    """ "Not covered" support questions, newest first, for the weekly review."""
    q = (
        sa.select(gap_log, questions.c.is_eval)
        .join(questions, questions.c.id == gap_log.c.question_id)
        .where(gap_log.c.reviewed == reviewed)
        .order_by(gap_log.c.created_at.desc())
        .limit(200)
    )
    if not include_eval:
        q = q.where(~questions.c.is_eval)
    with get_engine().connect() as conn:
        rows = conn.execute(q).all()
    return [
        {
            "id": r.id,
            "question": r.text_redacted,
            "searched": r.searched,
            "reviewed": r.reviewed,
            "action": r.action,
            "created_at": _iso(r.created_at),
        }
        for r in rows
    ]


@router.post("/gaps/{gap_id}/review", dependencies=[Depends(require_approver)])
def review_gap(gap_id: int, body: GapReview) -> dict:
    action = " ".join(body.action.split())
    if redact(action).found_any:
        raise HTTPException(422, "The note contains personal data")
    with get_engine().begin() as conn:
        row = conn.execute(
            sa.update(gap_log)
            .where(gap_log.c.id == gap_id)
            .values(reviewed=True, action=action)
            .returning(gap_log.c.id, gap_log.c.action)
        ).first()
    if row is None:
        raise HTTPException(404, "Gap not found")
    return {"id": row.id, "reviewed": True, "action": row.action}


# --- shared with the public chat page -----------------------------------------------


def public_suggestions(conn: sa.Connection, threshold: int, limit: int = 3) -> dict:
    """Starter chips and "Most asked this week" (architecture.md 3; FE-08, FE-11).

    Most asked: question groups from this week or last week asked at least ``threshold``
    times, that have an active trusted answer (staff approved), never advice or out of
    scope. The text shown is the approved question, without redaction markers.
    """
    starters = conn.execute(
        sa.select(suggested_questions.c.text, suggested_questions.c.category)
        .where(suggested_questions.c.active)
        .order_by(suggested_questions.c.sort_order, suggested_questions.c.id)
    ).all()
    since = week_start(datetime.now(IST)) - timedelta(days=7)
    rows = conn.execute(
        sa.select(question_groups.c.id, question_groups.c.count, trusted_answers.c.question_text)
        .join(questions, questions.c.group_id == question_groups.c.id)
        .join(replies, replies.c.question_id == questions.c.id)
        .join(trusted_answers, trusted_answers.c.source_reply_id == replies.c.id)
        .where(
            question_groups.c.week_start >= since,
            question_groups.c.count >= threshold,
            trusted_answers.c.status == "active",
            questions.c.intent.in_(SHOWN_INTENTS),
            ~questions.c.is_eval,
        )
        .order_by(question_groups.c.count.desc(), trusted_answers.c.approved_at.desc())
    ).all()
    most, seen = [], set()
    for r in rows:
        text = " ".join(r.question_text.split())
        if r.id in seen or "[" in text or len(text) > 200:
            continue
        seen.add(r.id)
        most.append({"text": text, "count": r.count})
        if len(most) >= limit:
            break
    return {"starters": [{"text": s.text, "category": s.category} for s in starters], "most_asked": most}


# --- evaluation reports (phase 6) ---------------------------------------------------


@router.get("/eval/report")
def eval_report() -> dict:
    """The latest run of each suite, the brief's three checks, a report per agent with its
    trend over runs, and live metrics from real traffic (architecture.md 11.3)."""
    from desk.evals.report import build_report

    return build_report(get_engine())
