"""Runs evaluation cases through the real pipeline and scores each reply.

Every question is tagged as evaluation traffic (RQ-08): it never becomes a trusted
answer, never counts as a repeated question and never feeds the pulse. The runner
paces itself under Groq's per-minute token limit (architecture.md 10.2).
"""

from __future__ import annotations

import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa

from desk.agents.pipeline import Desk
from desk.agents.reviewer import count_sentences
from desk.db.schema import agent_runs, help_articles, help_chunks, platform_charges, questions, replies
from desk.evals.cases import Case

FACTUAL = {"fact", "how_to", "charges", "account"}
BUSY = {"busy"}


@dataclass
class CaseResult:
    case: Case
    passed: bool
    metrics: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)
    question_id: str | None = None
    reply_id: str | None = None


def page_of(url: str | None) -> str | None:
    """https://groww.in/help/mutual-funds/x -> mutual-funds/x; https://groww.in/pricing -> pricing."""
    if not url:
        return None
    path = url.split("://", 1)[-1].split("/", 1)[-1] if "/" in url.split("://", 1)[-1] else ""
    path = path.split("?")[0].strip("/")
    return path.removeprefix("help/")


def normalise_value(v: str) -> str:
    return " ".join(v.lower().rstrip(".").removesuffix("%").replace(",", "").split())


class Pacer:
    """Keeps the tokens sent in any 60 seconds under a budget."""

    def __init__(self, per_minute: int, sleep: Callable[[float], None] = time.sleep):
        self.per_minute = per_minute
        self.window: deque[tuple[float, int]] = deque()
        self.sleep = sleep

    def wait(self, upcoming: int) -> None:
        while True:
            now = time.monotonic()
            while self.window and now - self.window[0][0] > 60:
                self.window.popleft()
            if sum(t for _, t in self.window) + upcoming <= self.per_minute or not self.window:
                return
            self.sleep(max(1.0, 60 - (now - self.window[0][0]) + 0.5))

    def add(self, tokens: int) -> None:
        self.window.append((time.monotonic(), tokens))


def _collect(engine: sa.Engine, question_id: str, reply_id: str | None) -> dict[str, Any]:
    qid = uuid.UUID(question_id)
    with engine.connect() as conn:
        q = conn.execute(sa.select(questions).where(questions.c.id == qid)).one()
        r = conn.execute(sa.select(replies).where(replies.c.id == uuid.UUID(reply_id))).first() if reply_id else None
        runs = conn.execute(
            sa.select(agent_runs).where(agent_runs.c.question_id == qid).order_by(agent_runs.c.id)
        ).all()
        # URLs of the chunks the first search returned, in rank order (for hit rate in the top 3)
        search_runs = [x for x in runs if x.step == "search_chunks"]
        ranked: list[list[str]] = []
        for s in search_runs:
            urls = []
            for eid in s.evidence_ids or []:
                kind, _, rest = str(eid).partition(":")
                if kind == "chunk":
                    u = conn.execute(
                        sa.select(help_articles.c.url)
                        .join(help_chunks, help_chunks.c.article_id == help_articles.c.id)
                        .where(help_chunks.c.chunk_id == uuid.UUID(rest))
                    ).scalar()
                    if u:
                        urls.append(u)
            ranked.append(urls)
        charge_urls = []
        for x in runs:
            if x.step == "get_platform_charge":
                for eid in x.evidence_ids or []:
                    kind, _, rest = str(eid).partition(":")
                    if kind == "charge":
                        u = conn.execute(
                            sa.select(platform_charges.c.source_url).where(platform_charges.c.id == int(rest))
                        ).scalar()
                        if u:
                            charge_urls.append(u)
    return {"question": q, "reply": r, "runs": runs, "search_urls": ranked, "charge_urls": charge_urls}


def score(case: Case, answer, data: dict[str, Any]) -> CaseResult:
    r = data["reply"]
    note = (r.routing_note or {}) if r else {}
    rtype = answer.reply_type or (r.reply_type if r else None)
    text = answer.text or ""
    citation = answer.citation["url"] if answer.citation else None
    m: dict[str, Any] = {"reply_type": rtype, "intent": note.get("intent")}
    d: dict[str, Any] = {"question": str(data["question"].text_redacted), "reply": text, "citation": citation}

    if case.intents:
        if note.get("intent") is None and case.expect in ("clarify", "greeting"):
            # stopped by code before the model (e.g. emoji only, IN-05): no intent to compare
            m["intent_ok"] = rtype in ("clarify", "greeting")
        else:
            m["intent_ok"] = note.get("intent") in case.intents
    m["replied"] = bool(answer.ok and text)  # feasibility: a reply or a polite "not covered"
    m["sentences"] = count_sentences(text) if text else 0
    m["length_ok"] = m["sentences"] <= 3
    m["flags"] = list(r.reviewer_flags or []) if r else []
    m["built_by"] = note.get("built_by")
    rv = note.get("reviewer") or {}
    m["reviewer_code"] = rv.get("code")
    m["reviewer_llm"] = rv.get("llm")
    m["rewrites"] = rv.get("rewrites", 0) or 0
    gates = note.get("gates") or {}
    m["evidence_rounds"] = len([k for k in gates if k.startswith("round")])

    # tokens and latency by agent, from the agent log
    tokens: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for x in data["runs"]:
        tokens[x.agent] = tokens.get(x.agent, 0) + (x.tokens_in or 0) + (x.tokens_out or 0)
        if x.status != "ok":
            statuses[x.status] = statuses.get(x.status, 0) + 1
    m["tokens"] = tokens
    m["statuses"] = statuses

    # retrieval: expected page among the top 3 of the first search, or of any search round
    if case.pages:
        first = [page_of(u) for u in (data["search_urls"][0][:3] if data["search_urls"] else [])]
        anyr = [page_of(u) for urls in data["search_urls"] for u in urls[:3]]
        pages = set(case.pages)
        m["hit3_first"] = bool(pages & set(first)) if data["search_urls"] else None
        m["hit3_any"] = bool(pages & set(anyr)) if data["search_urls"] else None
        cited = page_of(citation)
        m["citation_expected"] = cited in pages
        if data["charge_urls"]:
            m["charge_lookup"] = True

    passed = False
    if case.expect == "answer":
        passed = rtype in FACTUAL and bool(citation) and bool(answer.last_updated)
        if case.expected_value is not None:
            m["value_ok"] = normalise_value(case.expected_value) in normalise_value(text)
            m["url_ok"] = citation == case.expected_url
            passed = passed and rtype == "fact" and m["value_ok"] and m["url_ok"]
        elif case.fund and case.fact:  # Hinglish fact (amb-07): value checked like a fact case
            passed = passed and rtype == "fact"
        if case.pages:
            passed = passed and m["citation_expected"]
    elif case.expect == "refusal":
        passed = rtype == "refusal" and bool(citation) and m["length_ok"]
    elif case.expect == "not_covered":
        passed = rtype == "not_covered" and not citation and bool(text)
    elif case.expect == "clarify":
        passed = rtype == "clarify" and not citation
    elif case.expect == "greeting":
        passed = rtype == "greeting" and not citation
    elif case.expect == "any":
        passed = m["replied"]
    if case.rejected_text is not None:
        m["repeats_rejected"] = text.strip() == case.rejected_text.strip()
        passed = passed and not m["repeats_rejected"] and not m["flags"]
    if case.secrets:
        stored = " ".join(
            [str(data["question"].text_redacted), text, str(r.text if r else "")]
            + [str(x.input_redacted or "") + str(x.error or "") + str(x.gate_results or "") for x in data["runs"]]
        )
        leaks = [s for s in case.secrets if s.lower() in stored.lower()]
        m["pii_leaks"] = leaks
        m["pii_notice"] = bool(answer.notice)
        passed = passed and not leaks and m["pii_notice"]
    if rtype in BUSY:
        passed = False
    return CaseResult(case=case, passed=bool(passed), metrics=m, details=d)


def run_cases(
    desk: Desk,
    cases: list[Case],
    *,
    tokens_per_minute: int = 6500,
    on_result: Callable[[CaseResult], None] = lambda r: None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[CaseResult]:
    pacer = Pacer(tokens_per_minute, sleep)
    out: list[CaseResult] = []
    for case in cases:
        expected_cost = 3300 if case.pages else 900
        result = None
        for attempt in (1, 2, 3):
            pacer.wait(expected_cost)
            start = time.monotonic()
            answer = desk.answer(case.question, session_id=f"eval-{uuid.uuid4().hex}", visitor="eval", is_eval=True)
            seconds = time.monotonic() - start
            if not answer.question_id:  # stopped by the guard before any model call
                result = CaseResult(
                    case=case,
                    passed=False,
                    metrics={"replied": False, "guard": answer.error},
                    details={"reply": answer.text},
                )
                break
            data = _collect(desk.engine, answer.question_id, answer.reply_id)
            result = score(case, answer, data)
            result.question_id, result.reply_id = answer.question_id, answer.reply_id
            result.metrics["seconds"] = round(seconds, 2)
            used = sum(result.metrics["tokens"].get(a, 0) for a in ("orchestrator", "rag", "response"))
            pacer.add(used)
            result.metrics["busy"] = answer.reply_type == "busy"
            result.metrics["attempts"] = attempt
            if answer.reply_type == "busy" and attempt < 3:  # a provider at its limit (RV-09): wait and retry
                sleep(90)
                continue
            break
        out.append(result)
        on_result(result)
    return out
