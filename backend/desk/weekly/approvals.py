"""The human approval gate (problem-statement.md 6, 15; edge cases AP-xx).

The weekly job only creates pending approvals; nothing is written to Google Docs,
Gmail or the chat's canonical sources until a staff member approves that one
approval. Each approval does exactly one thing:

- docs_append:        append the pulse and explainer to the pulse Google Doc (MCP)
- gmail_draft:        create a Gmail draft with the pulse and explainer (MCP; sending is disabled)
- explainer_publish:  make the explainer a canonical source the chat reuses

Approving one never approves or runs another. A failed approval can be retried; the
retry runs only that action again.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from desk.config import get_settings
from desk.db.schema import approvals, explainers, pulses

ACTIONS = ("docs_append", "gmail_draft", "explainer_publish")


class ApprovalError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def create_approvals(
    conn: sa.Connection,
    *,
    pulse_id: int,
    explainer_id: int | None,
    doc_target: str | None,
    email_to: str | None,
    doc_blocks: list[dict],
    email_subject: str,
    email_body: str,
    explainer_preview: dict | None,
) -> list[int]:
    """Exactly what will be written and where, stored in the approval (problem-statement.md 5)."""
    rows = [
        dict(
            action_type="docs_append",
            target=doc_target or "(PULSE_DOC_ID not set)",
            pulse_id=pulse_id,
            explainer_id=explainer_id,
            payload={"document": doc_target, "blocks": doc_blocks},
        ),
        dict(
            action_type="gmail_draft",
            target=email_to or "(PULSE_EMAIL_TO not set)",
            pulse_id=pulse_id,
            explainer_id=explainer_id,
            payload={"to": [email_to] if email_to else [], "subject": email_subject, "body": email_body},
        ),
    ]
    if explainer_id is not None and explainer_preview:
        rows.append(
            dict(
                action_type="explainer_publish",
                target="Ask the Agent: canonical explainers",
                pulse_id=pulse_id,
                explainer_id=explainer_id,
                payload=explainer_preview,
            )
        )
    return [conn.execute(sa.insert(approvals).values(**r).returning(approvals.c.id)).scalar_one() for r in rows]


def decide(engine: sa.Engine, approval_id: int, approve: bool, mcp_factory, by: str | None = None) -> dict[str, Any]:
    """Approve (and run) or reject one pending approval. Only that approval changes."""
    now = datetime.now(UTC)
    with engine.begin() as conn:
        row = conn.execute(
            sa.update(approvals)
            .where(approvals.c.id == approval_id, approvals.c.status == "pending")
            .values(status="approved" if approve else "rejected", decided_at=now, decided_by=by)
            .returning(*approvals.c)
        ).first()
        if row is None:
            exists = conn.execute(sa.select(approvals.c.status).where(approvals.c.id == approval_id)).scalar()
            if exists is None:
                raise ApprovalError(404, "Approval not found")
            raise ApprovalError(409, f"This approval is already {exists}")  # AP: no double run
        if not approve:
            if row.action_type == "explainer_publish":
                conn.execute(sa.update(explainers).where(explainers.c.id == row.explainer_id).values(status="rejected"))
            return {"id": row.id, "status": "rejected"}

    return _execute(engine, row, mcp_factory)


def retry(engine: sa.Engine, approval_id: int, mcp_factory, settings=None, by: str | None = None) -> dict[str, Any]:
    """Run a failed approval again (for example after the Google sign-in expired).

    Only a failed approval can be retried, and only that one action runs. A missing doc id
    or email address is filled from the current settings. Earlier errors are kept in the
    result. If a Google call failed after Google had already written (a timeout), a retry
    can append twice, so staff check the doc before retrying a docs_append.
    """
    s = settings or get_settings()
    with engine.begin() as conn:
        row = conn.execute(
            sa.update(approvals)  # failed -> approved marks it as running, so a second retry gets 409
            .where(approvals.c.id == approval_id, approvals.c.status == "failed")
            .values(status="approved", decided_at=datetime.now(UTC), decided_by=by)
            .returning(*approvals.c)
        ).first()
        if row is None:
            exists = conn.execute(sa.select(approvals.c.status).where(approvals.c.id == approval_id)).scalar()
            if exists is None:
                raise ApprovalError(404, "Approval not found")
            raise ApprovalError(409, f"Only a failed approval can be retried; this one is {exists}")
        payload, target = dict(row.payload), row.target
        if row.action_type == "docs_append" and not payload.get("document") and s.pulse_doc_id:
            payload["document"] = target = s.pulse_doc_id
        if row.action_type == "gmail_draft" and not payload.get("to") and s.pulse_email_to:
            payload["to"], target = [s.pulse_email_to], s.pulse_email_to
        if payload != row.payload:
            conn.execute(sa.update(approvals).where(approvals.c.id == row.id).values(payload=payload, target=target))
            row = conn.execute(sa.select(approvals).where(approvals.c.id == row.id)).one()
    earlier = (row.result or {}).get("earlier_errors", []) + [(row.result or {}).get("error")]
    return _execute(engine, row, mcp_factory, earlier_errors=[e for e in earlier if e])


def _execute(engine: sa.Engine, row, mcp_factory, earlier_errors: list[str] | None = None) -> dict[str, Any]:
    """Run the one approved action outside the transaction: the result is recorded either way."""
    try:
        result = _run(engine, row, mcp_factory)
        status = "executed"
    except Exception as exc:  # the approval stays visible as failed, with the reason
        result, status = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}, "failed"
    if earlier_errors:
        result = {**result, "earlier_errors": earlier_errors}
    with engine.begin() as conn:
        conn.execute(
            sa.update(approvals)
            .where(approvals.c.id == row.id)
            .values(status=status, executed_at=datetime.now(UTC), result=result)
        )
    return {"id": row.id, "status": status, "result": result}


def _run(engine: sa.Engine, row, mcp_factory) -> dict[str, Any]:
    p = row.payload
    if row.action_type == "explainer_publish":
        with engine.begin() as conn:
            conn.execute(
                sa.update(explainers)
                .where(explainers.c.id == row.explainer_id)
                .values(status="approved", approved_at=datetime.now(UTC), indexed_at=None)
            )
        return {"published": True, "note": "The indexer adds it to Qdrant within a few minutes."}
    if row.action_type == "docs_append":
        if not p.get("document"):
            raise RuntimeError("PULSE_DOC_ID is not set")
        out = mcp_factory().append_to_doc(p["document"], p["blocks"])
        with engine.begin() as conn:
            conn.execute(sa.update(pulses).where(pulses.c.id == row.pulse_id).values(status="approved"))
        return out
    if row.action_type == "gmail_draft":
        if not p.get("to"):
            raise RuntimeError("PULSE_EMAIL_TO is not set")
        return mcp_factory().create_draft(p["to"], p["subject"], p["body"])
    raise RuntimeError(f"Unknown action {row.action_type}")
