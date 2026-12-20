"""Staff sign-in and the review queue (problem-statement.md 15; edge cases RQ-01 to RQ-08).

Each action changes only the one reply it names, and only if the version the
staff member saw is still current (RQ-01). Approved and edited replies become
trusted answers; rejected replies are withdrawn and form the evaluation set.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from desk.agents import replies as R
from desk.agents.reviewer import _URL, count_sentences
from desk.api.auth import StaffUser, check_password, issue_token, require_approver, require_staff
from desk.clients.mcp import McpClient
from desk.config import get_settings
from desk.db import get_engine
from desk.db.schema import (
    agent_runs,
    approvals,
    explainers,
    fact_checks,
    job_runs,
    pulses,
    questions,
    replies,
    review_cluster_members,
    review_clusters,
    reviews,
    themes,
    trusted_answers,
)
from desk.guard.pii import redact
from desk.weekly.approvals import ApprovalError, decide, retry
from desk.weekly.pulse import parse_pulse_markdown

router = APIRouter(prefix="/staff", tags=["staff"])


class Login(BaseModel):
    password: str = Field(max_length=200)


@router.post("/login")
def login(body: Login, request: Request) -> dict:
    check_password(request, body.password)
    token, exp = issue_token()
    return {"token": token, "expires_at": exp}


@router.get("/me")
def me(user: StaffUser = Depends(require_staff)) -> dict:
    """Who is signed in, and whether they may approve (the staff area shows it)."""
    return {
        "email": user.email,
        "role": user.role,
        "can_approve": user.can_approve,
        "is_admin": user.is_admin,
        "mode": get_settings().staff_auth,
    }


@router.get("/queue", dependencies=[Depends(require_staff)])
def queue(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None, pattern="^(sent_not_reviewed|approved|edited|rejected)$"),
    include_eval: bool = False,
    flagged_only: bool = False,
) -> dict:
    """Flagged replies first, then newest (RQ-07: paged)."""
    flagged = sa.func.jsonb_array_length(replies.c.reviewer_flags) > 0
    q = (
        sa.select(
            replies.c.id,
            replies.c.reply_type,
            replies.c.text,
            replies.c.edited_text,
            replies.c.citation_url,
            replies.c.last_updated,
            replies.c.reviewer_flags,
            replies.c.routing_note,
            replies.c.review_status,
            replies.c.version,
            replies.c.created_at,
            replies.c.is_eval,
            questions.c.text_redacted.label("question"),
            trusted_answers.c.status.label("trusted_status"),
        )
        .join(questions, questions.c.id == replies.c.question_id)
        .outerjoin(trusted_answers, trusted_answers.c.source_reply_id == replies.c.id)
    )
    if not include_eval:
        q = q.where(~replies.c.is_eval)
    if status:
        q = q.where(replies.c.review_status == status)
    if flagged_only:
        q = q.where(flagged)
    total = 0
    with get_engine().connect() as conn:
        total = conn.execute(sa.select(sa.func.count()).select_from(q.subquery())).scalar_one()
        rows = conn.execute(
            q.order_by(flagged.desc(), replies.c.created_at.desc()).limit(page_size).offset((page - 1) * page_size)
        ).all()
    return {
        "total": total,
        "page": page,
        "items": [
            {
                "reply_id": str(r.id),
                "question": r.question,
                "reply_type": r.reply_type,
                "text": r.text,
                "edited_text": r.edited_text,
                "citation_url": r.citation_url,
                "last_updated": r.last_updated.isoformat() if r.last_updated else None,
                "flags": r.reviewer_flags,
                "routing_note": r.routing_note,
                "status": r.review_status,
                "version": r.version,
                "created_at": r.created_at.isoformat(),
                "is_eval": r.is_eval,
                "trusted": r.trusted_status,  # active (reused), stale (RG-04) or removed
            }
            for r in rows
        ],
    }


class Action(BaseModel):
    version: int


class Edit(Action):
    text: str = Field(min_length=1, max_length=1500)


def _edit_problems(text: str) -> list[str]:
    """RQ-04, PII-14: staff edits pass the same guard and reply rules as the reviewer."""
    problems = []
    if redact(text).found_any:
        problems.append("contains personal data")
    if count_sentences(text) > 3:
        problems.append("more than 3 sentences")
    if _URL.search(text):
        problems.append("has a link inside the text (the citation is kept separately)")
    return problems


def _act(reply_id: str, version: int, values: dict, by: str) -> sa.Row:
    try:
        rid = uuid.UUID(reply_id)
    except ValueError as exc:
        raise HTTPException(404, "Reply not found") from exc
    engine = get_engine()
    with engine.begin() as conn:
        row = conn.execute(
            sa.update(replies)
            .where(replies.c.id == rid, replies.c.version == version)
            .values(**values, version=replies.c.version + 1, reviewed_at=datetime.now(UTC), reviewed_by=by)
            .returning(*replies.c)
        ).first()
        if row is None:
            exists = conn.execute(sa.select(replies.c.id).where(replies.c.id == rid)).first()
            if not exists:
                raise HTTPException(404, "Reply not found")
            raise HTTPException(409, "This reply changed since you opened it. Please reload.")  # RQ-01
        _sync_trusted_answer(conn, row)
    return row


def _sync_trusted_answer(conn: sa.Connection, row: sa.Row) -> None:
    """Approved and edited factual replies become trusted answers; rejected ones stop being reused."""
    existing = conn.execute(sa.select(trusted_answers.c.id).where(trusted_answers.c.source_reply_id == row.id)).first()
    if row.review_status == "rejected":
        if existing:  # RQ-03: the indexer removes it from Qdrant
            conn.execute(sa.update(trusted_answers).where(trusted_answers.c.id == existing.id).values(status="removed"))
        return
    if row.is_eval or row.reply_type not in R.FACTUAL_TYPES or not row.citation_url:
        return  # RQ-08: evaluation traffic never becomes a trusted answer
    q = conn.execute(
        sa.select(questions.c.text_redacted, questions.c.scheme_code).where(questions.c.id == row.question_id)
    ).one()
    values = dict(
        question_text=q.text_redacted,
        answer_text=row.edited_text or row.text,
        citation_url=row.citation_url,
        scheme_code=q.scheme_code,
        evidence_ids=row.evidence_ids or [],
        status="active",
        indexed_at=None,
        approved_at=datetime.now(UTC),
    )
    if existing:
        conn.execute(sa.update(trusted_answers).where(trusted_answers.c.id == existing.id).values(**values))
    else:
        conn.execute(sa.insert(trusted_answers).values(source_reply_id=row.id, **values))


def _out(row: sa.Row) -> dict:
    return {"reply_id": str(row.id), "status": row.review_status, "version": row.version}


@router.post("/replies/{reply_id}/approve")
def approve(reply_id: str, body: Action, user: StaffUser = Depends(require_approver)) -> dict:
    return _out(_act(reply_id, body.version, {"review_status": "approved"}, user.email))


@router.post("/replies/{reply_id}/edit")
def edit(reply_id: str, body: Edit, user: StaffUser = Depends(require_approver)) -> dict:
    problems = _edit_problems(body.text)
    if problems:
        raise HTTPException(422, {"problems": problems})
    return _out(_act(reply_id, body.version, {"review_status": "edited", "edited_text": body.text.strip()}, user.email))


@router.post("/replies/{reply_id}/reject")
def reject(reply_id: str, body: Action, user: StaffUser = Depends(require_approver)) -> dict:
    return _out(_act(reply_id, body.version, {"review_status": "rejected"}, user.email))


# --- weekly loop: pulse and the approval gate (phase 4) ---------------------------


@router.get("/pulses", dependencies=[Depends(require_staff)])
def list_pulses() -> list:
    """The weeks that have a pulse, newest first (week selector)."""
    with get_engine().connect() as conn:
        rows = conn.execute(
            sa.select(pulses.c.id, pulses.c.week_start, pulses.c.status).order_by(pulses.c.week_start.desc()).limit(52)
        ).all()
    return [{"id": r.id, "week_start": r.week_start.isoformat(), "status": r.status} for r in rows]


def _weekly_summary(conn: sa.Connection, week_start: date) -> dict:
    """Counts from the weekly job run, for pulses stored before ``details`` existed."""
    row = conn.execute(
        sa.select(job_runs.c.summary)
        .where(
            job_runs.c.job == "weekly", job_runs.c.status == "ok", job_runs.c.summary["week"].astext == str(week_start)
        )
        .order_by(job_runs.c.id.desc())
        .limit(1)
    ).scalar()
    return row or {}


@router.get("/pulses/latest", dependencies=[Depends(require_staff)])
def latest_pulse(week: date | None = None) -> dict:
    """The pulse for ``week`` (a Monday), or the newest one."""
    with get_engine().connect() as conn:
        q = sa.select(pulses)
        q = q.where(pulses.c.week_start == week) if week else q.order_by(pulses.c.week_start.desc()).limit(1)
        p = conn.execute(q).first()
        if p is None:
            return {"pulse": None}
        ts = conn.execute(sa.select(themes).where(themes.c.week_start == p.week_start).order_by(themes.c.rank)).all()
        clusters = conn.execute(
            sa.select(review_clusters.c.id, review_clusters.c.label, review_clusters.c.theme_id).where(
                review_clusters.c.week_start == p.week_start
            )
        ).all()
        ex = conn.execute(sa.select(explainers).where(explainers.c.week_start == p.week_start)).first()
        aps = conn.execute(
            sa.select(approvals.c.id, approvals.c.action_type, approvals.c.status).where(approvals.c.pulse_id == p.id)
        ).all()
        details = p.details
        if details is None:
            details = parse_pulse_markdown(p.body_md)
            run = _weekly_summary(conn, p.week_start)
            details.update(with_topic=run.get("with_topic"), themes_total=len(ts), fetch_failed=False)
    return {
        "pulse": {
            "id": p.id,
            "week_start": p.week_start.isoformat(),
            "body": p.body_md,
            "word_count": p.word_count,
            "status": p.status,
        },
        "details": details,
        "themes": [
            {
                "id": t.id,
                "name": t.name,
                "summary": t.summary,
                "review_count": t.review_count,
                "rank": t.rank,
                "clusters": [c.label for c in clusters if c.theme_id == t.id],
            }
            for t in ts
        ],
        "explainer": {"id": ex.id, "topic": ex.topic, "bullets": ex.bullets, "links": ex.links, "status": ex.status}
        if ex
        else None,
        "approvals": [{"id": a.id, "action": a.action_type, "status": a.status} for a in aps],
    }


@router.get("/themes/{theme_id}/reviews", dependencies=[Depends(require_staff)])
def theme_reviews(theme_id: int) -> dict:
    """Every review behind a theme, by cluster (traceability: each theme traces to real reviews)."""
    with get_engine().connect() as conn:
        t = conn.execute(sa.select(themes).where(themes.c.id == theme_id)).first()
        if t is None:
            raise HTTPException(404, "Theme not found")
        rows = conn.execute(
            sa.select(
                review_clusters.c.id.label("cluster_id"),
                review_clusters.c.label,
                reviews.c.review_id,
                reviews.c.content_redacted,
                reviews.c.score,
                reviews.c.review_at,
            )
            .join(review_cluster_members, review_cluster_members.c.cluster_id == review_clusters.c.id)
            .join(reviews, reviews.c.review_id == review_cluster_members.c.review_id)
            .where(review_clusters.c.theme_id == theme_id)
            .order_by(review_clusters.c.id, reviews.c.review_at.desc())
        ).all()
    by_cluster: dict[int, dict] = {}
    for r in rows:
        c = by_cluster.setdefault(r.cluster_id, {"id": r.cluster_id, "label": r.label, "reviews": []})
        c["reviews"].append(
            {"id": r.review_id, "text": r.content_redacted, "score": r.score, "date": r.review_at.date().isoformat()}
        )
    clusters = sorted(by_cluster.values(), key=lambda c: -len(c["reviews"]))
    return {"theme": {"id": t.id, "name": t.name, "review_count": t.review_count}, "clusters": clusters}


STATUS_JOBS = (  # data freshness strip: job name -> label
    ("nav", "NAV (AMFI, daily)"),
    ("ter", "Expense ratio (AMFI, weekly)"),
    ("groww_facts", "Groww scheme facts (weekly)"),
    ("help_pages", "Help pages (weekly)"),
    ("pricing", "Groww charges (weekly)"),
    ("reviews", "Play Store reviews (weekly)"),
    ("weekly", "Weekly pulse (weekly)"),
)


@router.get("/status", dependencies=[Depends(require_staff)])
def staff_status() -> dict:
    """Sidebar badges, the data freshness strip and the provider-limit banner (PV-02)."""
    since = datetime.now(UTC) - timedelta(hours=1)
    with get_engine().connect() as conn:
        latest = {}
        for job, _ in STATUS_JOBS:
            r = conn.execute(
                sa.select(job_runs.c.status, job_runs.c.started_at, job_runs.c.finished_at, job_runs.c.error)
                .where(job_runs.c.job == job)
                .order_by(job_runs.c.id.desc())
                .limit(1)
            ).first()
            latest[job] = r
        pending = conn.execute(
            sa.select(sa.func.count()).select_from(approvals).where(approvals.c.status.in_(["pending", "failed"]))
        ).scalar_one()
        flagged = conn.execute(
            sa.select(sa.func.count(sa.distinct(sa.tuple_(fact_checks.c.scheme_code, fact_checks.c.fact_type)))).where(
                fact_checks.c.result != "match", fact_checks.c.resolved_at.is_(None)
            )
        ).scalar_one()
        limited = conn.execute(
            sa.select(sa.func.count())
            .select_from(agent_runs)
            .where(agent_runs.c.status == "rate_limited", agent_runs.c.created_at >= since)
        ).scalar_one()
    return {
        "badges": {"approvals": pending, "flagged_facts": flagged},
        "provider_limited": limited > 0,
        "jobs": [
            {
                "job": job,
                "label": label,
                "status": latest[job].status if latest[job] else None,
                "last_run": latest[job].started_at.isoformat() if latest[job] else None,
                "problem": (latest[job].error or "")[:200] or None if latest[job] else None,
            }
            for job, label in STATUS_JOBS
        ],
    }


@router.get("/approvals", dependencies=[Depends(require_staff)])
def list_approvals(
    status: str | None = Query("pending", pattern="^(pending|approved|rejected|executed|failed|open|all)$"),
) -> list:
    q = (
        sa.select(approvals, pulses.c.week_start)
        .outerjoin(pulses, pulses.c.id == approvals.c.pulse_id)
        .order_by(approvals.c.requested_at.desc())
    )
    if status == "open":
        q = q.where(approvals.c.status.in_(["pending", "failed"]))
    elif status != "all":
        q = q.where(approvals.c.status == status)
    with get_engine().connect() as conn:
        rows = conn.execute(q.limit(50)).all()
    return [
        {
            "id": r.id,
            "action": r.action_type,
            "where": r.target,
            "what": r.payload,
            "status": r.status,
            "pulse_id": r.pulse_id,
            "week_start": r.week_start.isoformat() if r.week_start else None,
            "explainer_id": r.explainer_id,
            "requested_at": r.requested_at.isoformat(),
            "result": r.result,
        }
        for r in rows
    ]


def _decide(approval_id: int, approve: bool, by: str) -> dict:
    try:
        return decide(get_engine(), approval_id, approve, mcp_factory=McpClient, by=by)
    except ApprovalError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/approvals/{approval_id}/approve")
def approve_action(approval_id: int, user: StaffUser = Depends(require_approver)) -> dict:
    """Runs this one action only (AP: approving the pulse never approves the email)."""
    return _decide(approval_id, True, user.email)


@router.post("/approvals/{approval_id}/reject")
def reject_action(approval_id: int, user: StaffUser = Depends(require_approver)) -> dict:
    return _decide(approval_id, False, user.email)


@router.post("/approvals/{approval_id}/retry")
def retry_action(approval_id: int, user: StaffUser = Depends(require_approver)) -> dict:
    """Runs a failed approval again (for example after signing in to Google again); only that action."""
    try:
        return retry(get_engine(), approval_id, mcp_factory=McpClient, by=user.email)
    except ApprovalError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
