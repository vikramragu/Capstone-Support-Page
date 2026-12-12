"""The response loop (architecture.md 7.2 and 11.1): one fixed pipeline per message.

guard → save the redacted question → orchestrator → route → Agentic RAG →
reply (built by code, reused, or written by the Customer Response Agent) →
reviewer → save the reply → send. Only redacted text exists after the guard.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import sqlalchemy as sa

from desk.agents import replies as R
from desk.agents.harness import AgentContext, BudgetExceeded, BusyError, StepFailed, record_run
from desk.agents.orchestrator import Route, route
from desk.agents.rag import fact_route, search_route
from desk.agents.reviewer import code_checks, llm_check
from desk.agents.tools import education_link
from desk.agents.writer import write
from desk.config import Settings, get_settings
from desk.db.schema import gap_log, questions, replies
from desk.guard.chat_guard import ChatGuard, has_words, normalise
from desk.guard.pii import redact, redact_text
from desk.intake import accept_question

log = logging.getLogger("desk.pipeline")

SPLIT_MARKER = "[REMOVED: possible personal data split across messages]"
SUPPORT_INTENTS = {"how_to", "groww_charges", "account_specific"}
REFUSAL_LINK = {"advice": "advice", "comparison": "advice", "returns": "basics", "complaint": "complaint"}


@dataclass
class Answer:
    ok: bool
    reply_id: str | None = None
    question_id: str | None = None
    reply_type: str | None = None
    text: str | None = None
    citation: dict | None = None
    last_updated: str | None = None
    notice: str | None = None
    flagged: bool = False
    error: str | None = None  # empty, too_long, rate_limited, unavailable
    repeated: bool = False
    follow_ups: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def public(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "extra"}
        return d


@dataclass
class Desk:
    """Everything the pipeline needs. Clients are injected so tests can use fakes."""

    engine: sa.Engine
    groq: Any
    gemini: Any
    embedder: Any
    qdrant: Any
    settings: Settings = field(default_factory=get_settings)
    guard: ChatGuard | None = None

    def __post_init__(self) -> None:
        self.guard = self.guard or ChatGuard(self.settings)

    # --- entry point --------------------------------------------------------------

    def answer(
        self,
        message: str,
        *,
        session_id: str,
        visitor: str,
        is_tap: bool = False,
        is_eval: bool = False,
        progress: Callable[[str], None] = lambda s: None,
    ) -> Answer:
        g = self.guard.check(visitor, message)
        if not g.ok:
            return Answer(ok=False, error=g.reason, text=g.message)

        red = redact(message)
        text = red.text
        try:
            prev = self._previous(session_id)
        except Exception:  # RG-10
            return Answer(
                ok=False, error="unavailable", text="The service is unavailable right now. Please try again later."
            )

        # IN-03: the same message again within the window gets the earlier reply, no model calls.
        if prev and prev.reply_id and normalise(prev.text_redacted) == normalise(str(text)):
            if prev.age < timedelta(seconds=self.settings.repeat_window_seconds):
                return self._stored(prev.reply_id, repeated=True)

        # PII-09: personal data split across two messages.
        split = False
        if prev:
            joined = redact(f"{prev.text_redacted} {message}")
            if sum(joined.counts.values()) > sum(red.counts.values()) + sum(redact(prev.text_redacted).counts.values()):
                split = True
                with self.engine.begin() as conn:
                    conn.execute(
                        sa.update(questions).where(questions.c.id == prev.id).values(text_redacted=SPLIT_MARKER)
                    )

        accepted = accept_question(
            SPLIT_MARKER if split else message,
            session_id=session_id,
            engine=self.engine,
            is_tap=is_tap,
            is_eval=is_eval,
        )
        ctx = AgentContext(
            engine=self.engine,
            question_id=accepted.id,
            is_eval=is_eval,
            settings=self.settings,
            groq=self.groq,
            gemini=self.gemini,
            embedder=self.embedder,
            qdrant=self.qdrant,
            progress=progress,
        )
        note: dict[str, Any] = {"pii_removed": sorted(red.counts)} if red.counts else {}
        rt: Route | None = None
        scheme_code = None
        searched: list[str] = []
        if split:
            reply = R.Reply("clarify", R.SPLIT_PII)
        elif not has_words(str(text)):
            reply = R.Reply("clarify", R.UNCLEAR)
        else:
            try:
                progress("Understanding your question")
                rt = route(ctx, text, previous=prev.text_redacted if prev else None)
                reply, scheme_code, searched = self._dispatch(ctx, rt, text, prev.scheme_code if prev else None, note)
            except BusyError:
                reply = R.Reply("busy", R.BUSY, flags=["provider_busy"])
            except StepFailed:
                reply = R.Reply("not_covered", R.UNSAFE_FALLBACK, flags=["invalid_model_output"])
            except BudgetExceeded as exc:
                reply = R.not_covered(searched)
                note["budget"] = str(exc)
        if red.found_any:
            reply.notice = R.PII_NOTICE
        return self._save(ctx, accepted.id, rt, reply, scheme_code, searched, note, is_eval)

    # --- routing ------------------------------------------------------------------

    def _dispatch(
        self, ctx: AgentContext, rt: Route, text, session_scheme, note
    ) -> tuple[R.Reply, int | None, list[str]]:
        intent = rt.intent
        if intent == "fund_fact":
            out = fact_route(ctx, rt, session_scheme if (rt.follow_up or not rt.funds) else None)
            return self._checked(ctx, out.reply, note), (out.scheme.scheme_code if out.scheme else None), []
        if intent in REFUSAL_LINK:
            return self._checked(ctx, R.refusal(intent, education_link(ctx, REFUSAL_LINK[intent])), note), None, []
        fixed = {
            "charges_unclear": ("clarify", R.CHARGES_UNCLEAR),
            "withdrawal_unclear": ("clarify", R.WITHDRAWAL_UNCLEAR),
            "stock_or_ipo_details": ("not_covered", R.STOCK_DETAILS),
            "about_bot": ("greeting", R.ABOUT_BOT),
            "off_topic": ("greeting", R.OFF_TOPIC),
            "unclear": ("clarify", R.UNCLEAR),
            "greeting": ("greeting", R.THANKS if "thank" in str(text).lower() else R.GREETING),
        }
        if intent in fixed:
            return self._checked(ctx, R.Reply(*fixed[intent]), note), None, []
        # Search route: how_to, groww_charges, account_specific
        try:
            found = search_route(ctx, rt, text, None)
        except BusyError:
            raise
        except BudgetExceeded:
            raise
        except Exception as exc:  # RG-08, RG-09: Qdrant or embeddings down
            record_run(ctx, agent="rag", step="search", status="error", error=type(exc).__name__)
            return R.Reply("not_covered", R.CANT_SEARCH, flags=["search_unavailable"]), None, []
        note["gates"] = found.gate
        if found.trusted:
            t = found.trusted
            reply = R.Reply("how_to", t.text, evidence=[t], citation=t, last_updated=t.date, built_by="trusted_answer")
            return self._checked(ctx, reply, note), None, found.searched
        if not found.evidence:
            detail = R.ACCOUNT_NOTE if intent == "account_specific" else None
            return self._checked(ctx, R.not_covered(found.searched, detail), note), None, found.searched
        return self._written(ctx, rt, text, found.evidence, note, found.searched), None, found.searched

    # --- review -------------------------------------------------------------------

    def _checked(self, ctx: AgentContext, reply: R.Reply, note: dict) -> R.Reply:
        """Replies built by code or reused: code checks only (architecture.md 11.1)."""
        issues = code_checks(reply)
        record_run(
            ctx, agent="reviewer", step="code_checks", gate_results={"issues": issues, "built_by": reply.built_by}
        )
        note["reviewer"] = {"code": issues or "pass", "llm": "not needed"}
        if issues:
            return R.Reply("not_covered", R.UNSAFE_FALLBACK, flags=[f"reviewer: {i}" for i in issues])
        return reply

    def _written(self, ctx: AgentContext, rt: Route, text, evidence, note: dict, searched=()) -> R.Reply:
        """Writer → code checks → Gemini check; one rewrite; then the safe fallback (7.6)."""
        issues: list[str] = []
        draft: R.Reply | None = None
        for attempt in (1, 2):
            draft = write(
                ctx,
                question=text,
                intent=rt.intent,
                evidence=evidence,
                issues=issues or None,
                previous=draft.text if draft else None,
            )
            issues = code_checks(draft)
            record_run(ctx, agent="reviewer", step="code_checks", gate_results={"issues": issues, "attempt": attempt})
            if not issues:
                try:
                    review = llm_check(ctx, str(text), draft)
                except BusyError:  # RV-09: fail closed for written replies
                    note["reviewer"] = {"code": "pass", "llm": "unavailable"}
                    return R.Reply("busy", R.BUSY, flags=["reviewer_unavailable"])
                except StepFailed:
                    review = None
                if review is not None and review.ok:
                    note["reviewer"] = {"code": "pass", "llm": "pass", "rewrites": attempt - 1}
                    return draft
                issues = review.issues if review is not None else ["reviewer returned invalid output"]
            note["reviewer"] = {"attempt": attempt, "issues": issues}
        # Safe fallback names the documents searched (architecture.md 7.5) and is flagged for staff.
        fallback = R.not_covered(
            list(searched) or [e.title for e in evidence], "I couldn't confirm an answer from my sources."
        )
        fallback.flags = [f"reviewer: {i}" for i in issues]
        return fallback

    # --- persistence --------------------------------------------------------------

    def _previous(self, session_id: str):
        with self.engine.connect() as conn:
            return conn.execute(
                sa.select(
                    questions.c.id,
                    questions.c.text_redacted,
                    questions.c.scheme_code,
                    questions.c.created_at,
                    replies.c.id.label("reply_id"),
                    # age by the database's own clock, so app and database clock skew can't matter
                    (sa.func.now() - questions.c.created_at).label("age"),
                )
                .outerjoin(replies, replies.c.question_id == questions.c.id)
                .where(questions.c.session_id == session_id)
                .order_by(questions.c.created_at.desc())
                .limit(1)
            ).first()

    def _stored(self, reply_id, repeated: bool = False) -> Answer:
        with self.engine.connect() as conn:
            r = conn.execute(sa.select(replies).where(replies.c.id == reply_id)).one()
        note = r.routing_note or {}
        return Answer(
            ok=True,
            reply_id=str(r.id),
            question_id=str(r.question_id),
            reply_type=r.reply_type,
            text=r.edited_text or r.text,
            citation={"url": r.citation_url, "title": note.get("citation_title")} if r.citation_url else None,
            last_updated=r.last_updated.isoformat() if r.last_updated else None,
            flagged=bool(r.reviewer_flags),
            repeated=repeated,
        )

    def _save(self, ctx, question_id, rt, reply: R.Reply, scheme_code, searched, note, is_eval) -> Answer:
        cite = reply.citation if reply.reply_type not in R.NO_LINK_TYPES else None
        last_updated = reply.last_updated if reply.factual else None
        note.update(
            intent=rt.intent if rt else None,
            route=rt.model_dump() if rt else None,
            built_by=reply.built_by,
            sources_considered=[{"id": e.id, "title": e.title, "score": e.score} for e in reply.evidence],
            citation_title=cite.title if cite else None,
            tokens=ctx.tokens,
        )
        with self.engine.begin() as conn:
            reply_id = conn.execute(
                sa.insert(replies)
                .values(
                    question_id=question_id,
                    reply_type=reply.reply_type,
                    text=str(redact_text(reply.text)),
                    citation_url=cite.source_url if cite else None,
                    last_updated=last_updated,
                    routing_note=note,
                    reviewer_flags=reply.flags,
                    evidence_ids=[e.id for e in reply.evidence],
                    is_eval=is_eval,
                )
                .returning(replies.c.id)
            ).scalar_one()
            conn.execute(
                sa.update(questions)
                .where(questions.c.id == question_id)
                .values(intent=rt.intent if rt else None, scheme_code=scheme_code)
            )
            if reply.reply_type == "not_covered" and rt and rt.intent in SUPPORT_INTENTS and not is_eval:
                with_text = conn.execute(
                    sa.select(questions.c.text_redacted).where(questions.c.id == question_id)
                ).scalar_one()
                conn.execute(
                    sa.insert(gap_log).values(question_id=question_id, text_redacted=with_text, searched=searched[:10])
                )
        return Answer(
            ok=True,
            reply_id=str(reply_id),
            question_id=str(question_id),
            reply_type=reply.reply_type,
            text=reply.text,
            citation={"url": cite.source_url, "title": cite.title} if cite else None,
            last_updated=last_updated.isoformat() if last_updated else None,
            notice=reply.notice,
            flagged=bool(reply.flags),
            follow_ups=reply.follow_ups if reply.reply_type == "fact" and not reply.flags else [],
            extra={"tokens": ctx.tokens},
        )
