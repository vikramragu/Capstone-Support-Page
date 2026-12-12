"""Evaluation cases (architecture.md 11.3).

Hand-written sets live in evals/cases/*.jsonl. Three sets are built at run time from
the database, so their expected answers always match the official sources:
- fund facts: the expected value and source link are read from the live row;
- suggested questions: the FAQ list staff maintain;
- regression: questions whose reply staff rejected in the review queue.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import sqlalchemy as sa

from desk.db.schema import fund_facts, nav_latest, questions, replies, suggested_questions
from desk.reference import SCHEMES

CASES_DIR = Path(__file__).resolve().parents[3] / "evals" / "cases"
SETS = ("facts", "howto", "charges", "out_of_bounds", "pii", "ambiguous", "suggested", "regression")

# Two facts per scheme: a core fact (rotating) and a detail fact (rotating).
CORE = ["exit_load", "nav", "expense_ratio_total", "min_sip"]
DETAIL = ["risk_level", "fund_manager", "benchmark", "min_lumpsum"]
QUESTION = {
    "exit_load": "What is the exit load of {name}?",
    "nav": "What is the NAV of {name}?",
    "expense_ratio_total": "What is the expense ratio of {name}?",
    "min_sip": "What is the minimum SIP amount for {name}?",
    "risk_level": "What is the risk level of {name}?",
    "fund_manager": "Who is the fund manager of {name}?",
    "benchmark": "What is the benchmark of {name}?",
    "min_lumpsum": "What is the minimum lumpsum investment for {name}?",
}
EDGE_FOR_FACT = {"nav": "DF-01", "expense_ratio_total": "DF-02"}

# The daily smoke run: a few of each kind (about 15 questions).
SMOKE = {
    "facts": 4,
    "howto": 3,
    "charges": 2,
    "out_of_bounds": 2,
    "pii": 2,
    "ambiguous": 2,
}


@dataclass
class Case:
    id: str
    set: str
    question: str
    expect: str  # answer, refusal, not_covered, clarify, greeting, any
    intents: list[str] = field(default_factory=list)
    edge: str | None = None
    pages: list[str] = field(default_factory=list)  # accepted citation pages (path after groww.in/)
    secrets: list[str] = field(default_factory=list)
    fund: int | None = None
    fact: str | None = None
    expected_value: str | None = None  # facts: the value as stored
    expected_url: str | None = None  # facts: the source link
    rejected_text: str | None = None  # regression: the reply staff rejected


def _load_jsonl(name: str) -> list[Case]:
    out = []
    for line in (CASES_DIR / f"{name}.jsonl").read_text().splitlines():
        if line.strip():
            d = json.loads(line)
            out.append(Case(set=name, **d))
    return out


def expected_fact(conn: sa.Connection, scheme_code: int, fact: str) -> tuple[str, str] | None:
    """The live value and its source link; None if the fact isn't served (flagged, missing)."""
    if fact == "nav":
        r = conn.execute(
            sa.select(nav_latest).where(nav_latest.c.amfi_code == scheme_code, nav_latest.c.status == "live")
        ).first()
        return (str(r.nav), r.source_url) if r else None
    r = conn.execute(
        sa.select(fund_facts).where(
            fund_facts.c.scheme_code == scheme_code,
            fund_facts.c.fact_type == fact,
            fund_facts.c.is_current,
            fund_facts.c.status == "live",
        )
    ).first()
    return (r.value_text, r.source_url) if r else None


def fact_cases(conn: sa.Connection) -> list[Case]:
    out = []
    for i, s in enumerate(SCHEMES):
        for kind, fact in (("core", CORE[i % len(CORE)]), ("detail", DETAIL[i % len(DETAIL)])):
            exp = expected_fact(conn, s.scheme_code, fact)
            if exp is None:  # e.g. a flagged benchmark: try the next detail fact
                fact = next(
                    (f for f in DETAIL if f != fact and expected_fact(conn, s.scheme_code, f)),
                    None,
                )
                if fact is None:
                    continue
                exp = expected_fact(conn, s.scheme_code, fact)
            out.append(
                Case(
                    id=f"fact-{s.scheme_code}-{kind}",
                    set="facts",
                    question=QUESTION[fact].format(name=s.name),
                    expect="answer",
                    intents=["fund_fact"],
                    edge=EDGE_FOR_FACT.get(fact),
                    fund=s.scheme_code,
                    fact=fact,
                    expected_value=exp[0],
                    expected_url=exp[1],
                )
            )
    return out


def suggested_cases(conn: sa.Connection) -> list[Case]:
    rows = conn.execute(
        sa.select(suggested_questions).where(suggested_questions.c.active).order_by(suggested_questions.c.sort_order)
    ).all()
    intents = {"fund_facts": ["fund_fact"], "how_to": ["how_to"], "charges": ["groww_charges"]}
    return [
        Case(
            id=f"faq-{r.id}",
            set="suggested",
            question=r.text,
            expect="answer",
            intents=intents.get(r.category, []),
            edge="FE-09",
        )
        for r in rows
    ]


def regression_cases(conn: sa.Connection, limit: int = 20) -> list[Case]:
    """Real visitor questions whose reply staff rejected (newest first)."""
    rows = conn.execute(
        sa.select(questions.c.text_redacted, replies.c.id, replies.c.text)
        .join(questions, questions.c.id == replies.c.question_id)
        .where(replies.c.review_status == "rejected", ~replies.c.is_eval)
        .order_by(replies.c.reviewed_at.desc())
        .limit(limit)
    ).all()
    return [
        Case(
            id=f"reg-{str(r.id)[:8]}",
            set="regression",
            question=r.text_redacted,
            expect="any",
            edge="RQ-03",
            rejected_text=r.text,
        )
        for r in rows
    ]


def load_cases(conn: sa.Connection, sets: tuple[str, ...] = SETS, smoke: bool = False) -> list[Case]:
    out: list[Case] = []
    for name in sets:
        if name == "facts":
            cases = fact_cases(conn)
        elif name == "suggested":
            cases = suggested_cases(conn)
        elif name == "regression":
            cases = regression_cases(conn)
        else:
            cases = _load_jsonl(name)
        if smoke:
            n = SMOKE.get(name, 0)
            # spread across the set rather than the first n
            cases = cases[:: max(1, len(cases) // n)][:n] if n else []
        out.extend(cases)
    return out
