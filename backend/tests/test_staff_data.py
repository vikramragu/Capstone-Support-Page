"""Staff screens (phase 5): sources, explainers, flagged facts, suggested questions, gap log,
the public suggestions, and the code-built follow-up chips."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from desk.agents import replies as R
from desk.config import Settings
from desk.db import get_engine
from desk.db.schema import (
    fact_checks,
    fund_facts,
    gap_log,
    question_groups,
    questions,
    replies,
    suggested_questions,
    trusted_answers,
)
from desk.intake import IST, week_start

SCHEME = 118989  # HDFC Mid Cap Fund
TEST_FACT = "test_label"


def test_follow_ups_are_built_from_templates():
    assert R.follow_ups("HDFC Mid Cap Fund", ["exit_load"]) == [
        "What is the minimum SIP amount of HDFC Mid Cap Fund?",
        "What is the total expense ratio of HDFC Mid Cap Fund?",
    ]
    # FN-06: the second fund the reply offered comes first
    assert R.follow_ups("HDFC Mid Cap Fund", ["exit_load"], [("exit_load", "HDFC Small Cap Fund")])[0] == (
        "What is the exit load of HDFC Small Cap Fund?"
    )
    assert len(R.follow_ups("X", [], n=2)) == 2


@pytest.fixture
def engine():
    eng = get_engine()
    try:
        with eng.connect() as c:
            c.execute(sa.text("select 1 from schemes limit 1"))
    except Exception:
        pytest.skip("Local Postgres is not running")
    return eng


@pytest.fixture
def client(engine, monkeypatch):
    import desk.api.auth as auth

    s = Settings(staff_password="test-password", staff_token_secret="test-secret")
    monkeypatch.setattr(auth, "get_settings", lambda: s)
    auth._login_limiter = None
    from desk.api.main import app

    c = TestClient(app)
    token = c.post("/staff/login", json={"password": "test-password"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def test_staff_screens_need_the_token(engine):
    from desk.api.main import app

    c = TestClient(app)
    for path in ("/staff/sources", "/staff/explainers", "/staff/flagged-facts", "/staff/suggestions", "/staff/gaps"):
        assert c.get(path).status_code == 401, path


def test_sources_list_every_fact_with_its_link_and_date(client):
    body = client.get("/staff/sources", params={"scheme_code": SCHEME}).json()
    assert body["fund_facts"] and body["nav"]
    for f in body["fund_facts"]:
        assert f["source_url"].startswith("https://") and f["last_checked"] and f["scheme_code"] == SCHEME
    assert client.get("/staff/explainers", params={"status": "all"}).status_code == 200


@pytest.fixture
def flag(engine):
    with engine.begin() as c:
        fid = c.execute(
            sa.insert(fund_facts)
            .values(scheme_code=SCHEME, fact_type=TEST_FACT, value_text="Groww Equity Test", source="groww",
                    source_url="https://groww.in/x", last_checked=datetime.now(UTC), status="flagged")
            .returning(fund_facts.c.id)
        ).scalar_one()  # fmt: skip
        cid = c.execute(
            sa.insert(fact_checks)
            .values(scheme_code=SCHEME, fact_type=TEST_FACT, compared_for_date=date.today(), source_a="groww",
                    value_a="Groww Equity Test", source_b="official", result="unofficial_label")
            .returning(fact_checks.c.id)
        ).scalar_one()  # fmt: skip
    yield cid, fid
    with engine.begin() as c:
        c.execute(sa.delete(fact_checks).where(fact_checks.c.fact_type == TEST_FACT))
        c.execute(sa.delete(fund_facts).where(fund_facts.c.fact_type == TEST_FACT))


def current(engine):
    with engine.connect() as c:
        return c.execute(
            sa.select(fund_facts).where(fund_facts.c.fact_type == TEST_FACT, fund_facts.c.is_current)
        ).one()


def test_flagged_fact_confirm_and_no_second_resolve(client, engine, flag):
    cid, _ = flag
    listed = [f for f in client.get("/staff/flagged-facts").json() if f["id"] == cid]
    assert listed and listed[0]["values"][0]["value"] == "Groww Equity Test"
    r = client.post(f"/staff/flagged-facts/{cid}/resolve", json={"action": "confirm"})
    assert r.status_code == 200 and current(engine).status == "live"
    assert client.post(f"/staff/flagged-facts/{cid}/resolve", json={"action": "hide"}).status_code == 409
    assert not [f for f in client.get("/staff/flagged-facts").json() if f["id"] == cid]

    from jobs.groww_facts import _staff_decision

    with engine.connect() as c:  # the facts job keeps the decision while Groww shows the same value
        assert _staff_decision(c, SCHEME, TEST_FACT, "Groww Equity Test") == "confirmed"
        assert _staff_decision(c, SCHEME, TEST_FACT, "Something new") is None


def test_flagged_fact_correction_needs_an_official_link(client, engine, flag):
    cid, _ = flag
    bad = {"action": "correct", "value": "NIFTY 50 TRI", "source_url": "https://example.com/x"}
    assert client.post(f"/staff/flagged-facts/{cid}/resolve", json=bad).status_code == 422
    good = {**bad, "source_url": "https://www.amfiindia.com/some-page"}
    assert client.post(f"/staff/flagged-facts/{cid}/resolve", json=good).status_code == 200
    f = current(engine)
    assert (f.value_text, f.source, f.status) == ("NIFTY 50 TRI", "amfi", "live")


@pytest.fixture
def keep_suggestions(engine):
    with engine.connect() as c:
        before = {r.id: r.sort_order for r in c.execute(sa.select(suggested_questions))}
    yield before
    with engine.begin() as c:
        c.execute(sa.delete(suggested_questions).where(suggested_questions.c.id.not_in(before or [-1])))
        for sid, order in before.items():
            c.execute(sa.update(suggested_questions).where(suggested_questions.c.id == sid).values(sort_order=order))


def test_suggestions_add_edit_hide_reorder(client, keep_suggestions):
    a = client.post("/staff/suggestions", json={"text": "How do I start a SIP test?", "category": "how_to"}).json()
    assert (
        client.post("/staff/suggestions", json={"text": "My PAN is ABCDE1234F ok", "category": "how_to"}).status_code
        == 422
    )
    assert client.post("/staff/suggestions", json={"text": "Which fund?", "category": "advice"}).status_code == 422
    r = client.patch(f"/staff/suggestions/{a['id']}", json={"active": False}).json()
    assert r["active"] is False
    starters = [s["text"] for s in client.get("/chat/suggestions").json()["starters"]]
    assert "How do I start a SIP test?" not in starters  # hidden ones are not public
    ids = [s["id"] for s in client.get("/staff/suggestions").json()]
    assert client.post("/staff/suggestions/order", json={"ids": ids[:-1]}).status_code == 422
    out = client.post("/staff/suggestions/order", json={"ids": list(reversed(ids))}).json()
    assert [s["id"] for s in out] == list(reversed(ids))


def test_gap_log_review(client, engine):
    sid = f"test-gap-{uuid.uuid4().hex[:8]}"
    with engine.begin() as c:
        qid = c.execute(
            sa.insert(questions)
            .values(session_id=sid, text_redacted="How do I pledge shares?")
            .returning(questions.c.id)
        ).scalar_one()
        gid = c.execute(
            sa.insert(gap_log).values(question_id=qid, text_redacted="How do I pledge shares?", searched=["Groww help"])
            .returning(gap_log.c.id)
        ).scalar_one()  # fmt: skip
    try:
        assert any(g["id"] == gid for g in client.get("/staff/gaps").json())
        r = client.post(f"/staff/gaps/{gid}/review", json={"action": "add the pledge help page"})
        assert r.status_code == 200
        assert not any(g["id"] == gid for g in client.get("/staff/gaps").json())
        assert any(g["id"] == gid for g in client.get("/staff/gaps", params={"reviewed": True}).json())
    finally:
        with engine.begin() as c:
            c.execute(sa.delete(gap_log).where(gap_log.c.id == gid))
            c.execute(sa.delete(questions).where(questions.c.id == qid))


def test_most_asked_shows_only_approved_support_questions(client, engine):
    """FE-08, FE-11: a group needs an active trusted answer and a support intent."""
    week = week_start(datetime.now(IST))
    made = []
    with engine.begin() as c:
        for intent, text in (("how_to", "How do I change my SIP date test?"), ("advice", "Which fund is best test?")):
            g = c.execute(
                sa.insert(question_groups).values(week_start=week, canonical_text=text, count=9)
                .returning(question_groups.c.id)
            ).scalar_one()  # fmt: skip
            q = c.execute(
                sa.insert(questions).values(session_id=f"test-ma-{uuid.uuid4().hex[:8]}", text_redacted=text,
                                            intent=intent, group_id=g).returning(questions.c.id)
            ).scalar_one()  # fmt: skip
            r = c.execute(
                sa.insert(replies).values(question_id=q, reply_type="how_to", text="x", review_status="approved")
                .returning(replies.c.id)
            ).scalar_one()  # fmt: skip
            t = c.execute(
                sa.insert(trusted_answers).values(source_reply_id=r, question_text=text, answer_text="x")
                .returning(trusted_answers.c.id)
            ).scalar_one()  # fmt: skip
            made.append((g, q, r, t))
    try:
        texts = [m["text"] for m in client.get("/chat/suggestions").json()["most_asked"]]
        assert "How do I change my SIP date test?" in texts and "Which fund is best test?" not in texts
        with engine.begin() as c:  # FE-08: a stale answer drops out
            c.execute(sa.update(trusted_answers).where(trusted_answers.c.id == made[0][3]).values(status="stale"))
        texts = [m["text"] for m in client.get("/chat/suggestions").json()["most_asked"]]
        assert "How do I change my SIP date test?" not in texts
    finally:
        with engine.begin() as c:
            for g, q, r, t in made:
                c.execute(sa.delete(trusted_answers).where(trusted_answers.c.id == t))
                c.execute(sa.delete(replies).where(replies.c.id == r))
                c.execute(sa.delete(questions).where(questions.c.id == q))
                c.execute(sa.delete(question_groups).where(question_groups.c.id == g))


def test_pulse_markdown_round_trip():
    """Older pulses have no details column; their text is parsed back into the same fields."""
    from desk.weekly.pulse import Pulse, RepeatedQuestion, parse_pulse_markdown

    p = Pulse(
        week_start=date(2026, 11, 23),
        total_reviews=754,
        themes=[],
        quotes=[],
        repeated=[RepeatedQuestion("Can I change my SIP date?", 5)],
        headline="Users are confused by charges",
        actions=["One", "Two", "Three"],
    )
    parsed = parse_pulse_markdown(p.markdown())
    want = p.details()
    for k in ("week_label", "headline", "total_reviews", "repeated", "actions"):
        assert parsed[k] == want[k], k


def test_real_pulse_parses_with_three_themes_and_quotes(engine):
    from desk.db.schema import pulses
    from desk.weekly.pulse import parse_pulse_markdown

    with engine.connect() as c:
        body = c.execute(sa.select(pulses.c.body_md).order_by(pulses.c.week_start.desc()).limit(1)).scalar()
    if body is None:
        pytest.skip("No pulse stored yet")
    d = parse_pulse_markdown(body)
    assert len(d["top_themes"]) == 3 and all(t["quote"] for t in d["top_themes"]) and len(d["actions"]) == 3


def test_pulse_status_and_theme_reviews_endpoints(client):
    weeks = client.get("/staff/pulses").json()
    status = client.get("/staff/status").json()
    assert {"approvals", "flagged_facts"} <= set(status["badges"]) and len(status["jobs"]) == 7
    if not weeks:
        pytest.skip("No pulse stored yet")
    body = client.get("/staff/pulses/latest", params={"week": weeks[0]["week_start"]}).json()
    assert body["details"]["top_themes"] and body["themes"]
    t = body["themes"][0]
    rv = client.get(f"/staff/themes/{t['id']}/reviews").json()
    assert sum(len(c["reviews"]) for c in rv["clusters"]) == t["review_count"]
    assert client.get("/staff/themes/999999999/reviews").status_code == 404
