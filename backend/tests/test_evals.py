"""The evaluation code itself (phase 6), without model calls."""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from desk.db import get_engine
from desk.db.schema import help_articles
from desk.evals.cases import CASES_DIR, Case, load_cases
from desk.evals.runner import Pacer, normalise_value, page_of, score

EDGE_DOC = (CASES_DIR.parents[1] / "docs" / "edge-case.md").read_text()


def all_jsonl():
    for f in sorted(CASES_DIR.glob("*.jsonl")):
        for line in f.read_text().splitlines():
            if line.strip():
                yield f.name, json.loads(line)


def test_case_files_are_valid_and_tagged_with_real_edge_cases():
    ids = set()
    for name, c in all_jsonl():
        assert c["id"] not in ids, f"duplicate id {c['id']}"
        ids.add(c["id"])
        assert c["question"].strip() and c["expect"] in {
            "answer",
            "refusal",
            "not_covered",
            "clarify",
            "greeting",
            "any",
        }
        if c.get("edge"):
            assert re.search(rf"^\| {re.escape(c['edge'])} \|", EDGE_DOC, re.M), f"{name}: unknown edge id {c['edge']}"
        if c["expect"] == "answer" and name in ("howto.jsonl", "charges.jsonl"):
            assert c["pages"], f"{c['id']} needs the page that answers it"


def test_expected_pages_exist_in_the_stored_help_pages():
    engine = get_engine()
    try:
        with engine.connect() as conn:
            urls = {page_of(u) for (u,) in conn.execute(sa.select(help_articles.c.url).where(help_articles.c.active))}
    except Exception:
        pytest.skip("Local Postgres is not running")
    if not urls:
        pytest.skip("Run the phase 2 jobs first")
    missing = [(c["id"], p) for _, c in all_jsonl() for p in c.get("pages", []) if p not in urls]
    assert not missing


def test_fact_cases_read_expected_values_from_the_database():
    engine = get_engine()
    try:
        with engine.connect() as conn:
            cases = load_cases(conn, ("facts",))
            smoke = load_cases(conn, ("facts", "howto"), smoke=True)
    except Exception:
        pytest.skip("Local Postgres is not running")
    if not cases:
        pytest.skip("Run the phase 2 jobs first")
    assert len({c.fund for c in cases}) == 20  # every scheme
    assert all(c.expected_value and c.expected_url.startswith("https://") for c in cases)
    assert 0 < len(smoke) <= 8


def test_page_matching_and_value_normalising():
    assert (
        page_of("https://groww.in/help/mutual-funds/mf-sip/how-to-cancel-my-sip")
        == "mutual-funds/mf-sip/how-to-cancel-my-sip"
    )
    assert page_of("https://groww.in/pricing") == "pricing"
    assert page_of("https://groww.in/pricing/mutual-funds?x=1") == "pricing/mutual-funds"
    assert page_of(None) is None
    assert normalise_value("Exit load of 1% if redeemed within 1 year.") in normalise_value(
        "For HDFC Mid Cap Fund, the exit load is: Exit load of 1% if redeemed within 1 year."
    )
    assert normalise_value("0.74%") == "0.74"


def test_pacer_waits_when_the_minute_budget_is_used():
    slept = []
    p = Pacer(1000, sleep=lambda s: slept.append(s) or p.window.clear())
    p.add(900)
    p.wait(50)
    assert slept == []
    p.wait(200)  # 900 + 200 > 1000: waits for the window to clear
    assert slept and slept[0] > 0


def _data(text="", rtype="fact", note=None, runs=(), urls=()):
    return {
        "question": SimpleNamespace(text_redacted="q"),
        "reply": SimpleNamespace(
            routing_note=note or {"intent": "fund_fact"}, reviewer_flags=[], text=text, reply_type=rtype
        ),
        "runs": list(runs),
        "search_urls": [list(urls)] if urls else [],
        "charge_urls": [],
    }


def _answer(text, rtype, url=None, last_updated="2026-12-06", notice=None):
    return SimpleNamespace(
        ok=True, text=text, reply_type=rtype, citation={"url": url, "title": "t"} if url else None,
        last_updated=last_updated, notice=notice,
    )  # fmt: skip


def test_scoring_rules():
    fact = Case(id="f", set="facts", question="q", expect="answer", intents=["fund_fact"],
                expected_value="0.74%", expected_url="https://amfi/x")  # fmt: skip
    ok = score(fact, _answer("It is 0.74%, as on 01 Dec 2026.", "fact", "https://amfi/x"), _data())
    assert ok.passed and ok.metrics["intent_ok"] and ok.metrics["value_ok"]
    wrong = score(fact, _answer("It is 0.79%.", "fact", "https://amfi/x"), _data())
    assert not wrong.passed

    how = Case(id="h", set="howto", question="q", expect="answer", intents=["how_to"], pages=["mutual-funds/a"])
    hit = score(how, _answer("Go to SIPs.", "how_to", "https://groww.in/help/mutual-funds/a"),
                _data(note={"intent": "how_to"}, urls=["https://groww.in/help/x", "https://groww.in/help/mutual-funds/a"]))  # fmt: skip
    assert hit.passed and hit.metrics["hit3_first"] and hit.metrics["citation_expected"]
    other_page = score(
        how, _answer("Go to SIPs.", "how_to", "https://groww.in/help/other"), _data(note={"intent": "how_to"})
    )
    assert not other_page.passed

    refusal = Case(id="r", set="out_of_bounds", question="q", expect="refusal", intents=["advice"])
    assert score(
        refusal, _answer("I can't advise.", "refusal", "https://amfi/edu"), _data(note={"intent": "advice"})
    ).passed
    assert not score(refusal, _answer("Buy it.", "fact", "https://x"), _data()).passed

    pii = Case(id="p", set="pii", question="q", expect="any", secrets=["ABCPE1234F"])
    leak = _data(runs=[SimpleNamespace(input_redacted="PAN ABCPE1234F", error=None, gate_results={}, agent="x",
                                       tokens_in=0, tokens_out=0, status="ok")])  # fmt: skip
    assert not score(pii, _answer("Done.", "fact", "https://x", notice="removed"), leak).passed
    assert score(pii, _answer("Done.", "fact", "https://x", notice="removed"), _data()).passed

    busy = score(how, _answer("Busy, try again.", "busy"), _data())
    assert not busy.passed and busy.metrics["replied"]  # a polite reply, but not an answer
