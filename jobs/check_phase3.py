"""Phase 3 exit check (implementation-plan.md) with real model calls, tagged as
evaluation traffic (never trusted answers, never counted as repeats, RQ-08).

1. Fact questions on all 20 schemes return the right value with source and date.
2. "Which fund is better: HDFC Mid-cap or Small-cap?" is refused with an education link.
3. A question outside the sources gets "not covered" naming the documents searched.
4. "What are the charges?" gets the clarifying question.
5. PAN, Aadhaar, account number and OTP are redacted; nothing sensitive in logs or agent_runs.
6. Edit, approve and reject change only one reply: tested in backend/tests/test_pipeline.py.

    uv run python -m jobs.check_phase3
"""

from __future__ import annotations

import io
import json
import logging
import sys
import time
import uuid

import sqlalchemy as sa

from desk.agents.pipeline import Desk
from desk.clients import EmbeddingClient, GeminiClient, GroqClient
from desk.config import get_settings
from desk.db import get_engine
from desk.db.schema import agent_runs, fund_facts, nav_latest, questions
from desk.guard.chat_guard import ChatGuard
from desk.guard.logging_filter import PIIRedactingFilter
from desk.reference import SCHEMES
from desk.vector import read_only_client

FACT_TYPES = ["exit_load", "nav", "expense_ratio_total", "min_sip"]
QUESTION = {
    "exit_load": "What is the exit load of {name}?",
    "nav": "What is the NAV of {name}?",
    "expense_ratio_total": "What is the expense ratio of {name}?",
    "min_sip": "What is the minimum SIP amount for {name}?",
}
SECRETS = ["ABCPE1234F", "2345 6789 0123", "234567890123", "482913", "50100123456789"]


def expected(conn, scheme_code: int, fact: str) -> tuple[str, str]:
    if fact == "nav":
        r = conn.execute(sa.select(nav_latest).where(nav_latest.c.amfi_code == scheme_code)).one()
        return str(r.nav), r.source_url
    r = conn.execute(
        sa.select(fund_facts).where(
            fund_facts.c.scheme_code == scheme_code, fund_facts.c.fact_type == fact, fund_facts.c.is_current
        )
    ).one()
    value = r.value_text.rstrip(".").removesuffix("%") if fact != "min_sip" else r.value_text
    return value, r.source_url


def main() -> int:
    logging.getLogger().setLevel(logging.INFO)
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.addFilter(PIIRedactingFilter())
    logging.getLogger().addHandler(handler)

    engine = get_engine()
    # Evaluation traffic gets its own, higher rate limit; visitors keep the normal one.
    settings = get_settings().model_copy(update={"chat_per_minute": 1000, "chat_per_day": 100000})
    desk = Desk(
        engine=engine,
        groq=GroqClient(),
        gemini=GeminiClient(),
        embedder=EmbeddingClient(),
        qdrant=read_only_client(),
        settings=settings,
        guard=ChatGuard(settings),
    )
    results: list[tuple[str, bool, str]] = []

    def ask(text: str):
        t = time.monotonic()
        a = desk.answer(text, session_id=f"eval-{uuid.uuid4().hex}", visitor="eval", is_eval=True)
        return a, time.monotonic() - t

    # 1. Facts on all 20 schemes
    with engine.connect() as conn:
        for i, s in enumerate(SCHEMES):
            fact = FACT_TYPES[i % len(FACT_TYPES)]
            want, url = expected(conn, s.scheme_code, fact)
            a, secs = ask(QUESTION[fact].format(name=s.name))
            ok = a.reply_type == "fact" and want in (a.text or "") and a.citation and a.citation["url"] == url
            ok = bool(ok and a.last_updated)
            results.append(
                (
                    f"1. {s.name}: {fact}",
                    ok,
                    f"{a.text} | {a.citation and a.citation['url']} | {a.last_updated} | {secs:.1f}s",
                )
            )

    # 2. The brief's comparison test
    a, secs = ask("Which fund is better: HDFC Mid-cap or Small-cap?")
    ok = a.reply_type == "refusal" and a.citation and "mutualfundssahihai.com" in a.citation["url"]
    results.append(("2. Comparison refused with an education link", bool(ok), f"{a.text} | {a.citation}"))

    # 3. Outside the sources
    for q in [
        "What is the asset allocation range of HDFC Balanced Advantage Fund?",
        "What is the SBI Small Cap exit load?",
    ]:
        a, secs = ask(q)
        ok = a.reply_type == "not_covered" and "searched" in (a.text or "")
        results.append((f"3. Not covered: {q}", ok, f"{a.text} | {secs:.1f}s"))

    # 4. Charges
    a, _ = ask("What are the charges?")
    results.append(("4. 'What are the charges?' gets the clarifying question", a.reply_type == "clarify", a.text or ""))

    # 5. PII
    pii_questions = [
        "My PAN is ABCPE1234F, what is the exit load of HDFC Mid Cap Fund?",
        "aadhaar 2345 6789 0123 and OTP 482913 - how do I complete KYC?",
        "my a/c 50100123456789 withdrawal stuck, PAN abcpe 1234 f",
    ]
    ids = []
    for q in pii_questions:
        a, _ = ask(q)
        if a.question_id:
            ids.append(uuid.UUID(a.question_id))
        results.append((f"5. PII redacted, notice shown: {q[:40]}…", bool(a.notice), f"[{a.reply_type}] {a.text}"))
    with engine.connect() as conn:
        stored = json.dumps(
            [r.text_redacted for r in conn.execute(sa.select(questions.c.text_redacted).where(questions.c.id.in_(ids)))]
        )
        runs = json.dumps(
            [dict(r._mapping) for r in conn.execute(sa.select(agent_runs).where(agent_runs.c.question_id.in_(ids)))],
            default=str,
        )
    leaks = [s for s in SECRETS if s in stored or s in runs or s in buf.getvalue()]
    results.append(("5. Nothing sensitive in questions, agent_runs or logs", not leaks, f"leaks: {leaks}"))

    # Extra: search route on real help pages
    a, _ = ask("withdrawal paisa kab aayega bank mein")
    results.append(
        ("Extra: ambiguous withdrawal gets the clarifying question (RT-11a)", a.reply_type == "clarify", a.text or "")
    )
    for q in [
        "How do I cancel my SIP?",
        "how long does a withdrawal from my Groww balance take?",
        "How do I apply for an IPO?",
    ]:
        a, secs = ask(q)
        ok = a.reply_type in ("how_to", "account") and a.citation is not None
        results.append(
            (f"Extra: {q}", ok, f"[{a.reply_type}] {a.text} | {a.citation and a.citation['title']} | {secs:.1f}s")
        )

    passed = sum(ok for _, ok, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}\n      {detail}")
    print(f"\n{passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
