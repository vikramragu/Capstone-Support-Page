"""Weekly loop pieces: topic filter, clusters, pulse caps and quotes, explainer checks,
the MCP client, and the approval gate (integration: Postgres)."""

import json
from datetime import date

import httpx
import pytest
import sqlalchemy as sa

from desk.agents.harness import Evidence
from desk.clients.mcp import McpClient, McpError
from desk.config import Settings, get_settings
from desk.db import get_engine
from desk.db.schema import approvals, explainers, pulses
from desk.weekly.approvals import ApprovalError, create_approvals, decide, retry
from desk.weekly.clustering import Cluster, Theme, has_topic, make_clusters
from desk.weekly.explainer import Explainer, check_explainer
from desk.weekly.pulse import Pulse, RepeatedQuestion, pick_quote

# --- topic filter and clusters ------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "keep"),
    [
        ("very good app nice app", False),
        ("Thank you so much 😊", False),
        ("withdrawal not credited to bank after 3 days", True),
        ("brokerage charged more than 20 rupees on intraday", True),
        ("sip band karna hai par option nahi mil raha", True),
        ("bad", False),
    ],
)
def test_has_topic(text, keep):
    assert has_topic(text) is keep


def test_make_clusters_groups_similar_vectors():
    reviews = [(f"r{i}", f"text {i}") for i in range(40)]
    vectors = [[1.0, 0.0, 0.0] if i < 20 else [0.0, 1.0, 0.0] for i in range(40)]
    clusters = make_clusters(reviews, vectors, max_clusters=2, samples=5)
    assert sorted(len(c.review_ids) for c in clusters) == [20, 20]
    assert {r for c in clusters for r in c.review_ids} == {f"r{i}" for i in range(40)}
    assert all(len(c.samples) == 5 for c in clusters)


# --- pulse ---------------------------------------------------------------------------


def theme(name, n, samples):
    c = Cluster(index=0, review_ids=[f"{name}{i}" for i in range(n)], samples=samples, label=name)
    return Theme(name=name, summary=f"{name} summary", clusters=[c])


def test_pulse_quotes_are_verbatim_and_caps_hold():
    t1 = theme(
        "Withdrawals", 40, [("a1", "my withdrawal is not credited to my bank account even after two working days now")]
    )
    t2 = theme(
        "Charges",
        30,
        [("b1", "PAN [PAN] issue"), ("b2", "why is brokerage more than twenty rupees on every intraday order placed")],
    )
    used: set[str] = set()
    quotes = [pick_quote(t1, used), pick_quote(t2, used)]
    assert quotes[1][0] == "b2"  # a review with redacted text is never quoted
    p = Pulse(
        week_start=date(2026, 11, 23),
        total_reviews=754,
        themes=[t1, t2],
        quotes=quotes,
        repeated=[RepeatedQuestion("How do I cancel my SIP?", 6)],
        headline="Withdrawals dominate.",
        insights=["Users wait for money.", "Users are confused by brokerage."],
        actions=["A", "B", "C"],
    )
    md = p.markdown()
    for _, q in quotes:
        assert f'"{q}"' in md
    assert '"How do I cancel my SIP?" (6 times)' in md
    assert p.word_count() <= 250
    assert p.doc_blocks()[0]["type"] == "heading2"


# --- explainer ----------------------------------------------------------------------

E1 = Evidence(
    id="chunk:1",
    text="It may take up to 1 business day for the money to reflect in your bank account.",
    source_url="https://groww.in/help/a",
    title="How do I withdraw money?",
    source_tier="groww_help",
)
E2 = Evidence(
    id="chunk:2",
    text="It may take up to 1 working day for the amount to appear in your bank account.",
    source_url="https://groww.in/help/b",
    title="How do I check my withdrawal request?",
    source_tier="groww_help",
)


def test_explainer_checks():
    good = Explainer(
        "q",
        "Withdrawal timing",
        ["Withdrawals can take up to 1 business day to reach your bank."],
        ["https://groww.in/help/a", "https://groww.in/help/b"],
        [E1, E2],
    )
    assert check_explainer(good, 6) == []
    bad = Explainer(
        "q", "t", [f"Bullet {i}." for i in range(7)] + ["It takes 3 days."], ["https://groww.in/help/a"], [E1, E2]
    )
    issues = check_explainer(bad, 6)
    assert "needs 1 to 6 bullets, has 8" in issues
    assert "needs exactly two different official links" in issues
    assert any("numbers not in the evidence" in i for i in issues)


# --- MCP client -------------------------------------------------------------------


def mcp_settings():
    return Settings(_env_file=None, mcp_url="http://127.0.0.1:9/mcp", mcp_auth_token="tok")


def test_mcp_client_parses_sse_and_sends_bearer():
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        payload = {
            "jsonrpc": "2.0",
            "id": seen["body"]["id"],
            "result": {"structuredContent": {"status": "draft_created", "draft_id": "d1"}},
        }
        return httpx.Response(200, text=f"event: message\ndata: {json.dumps(payload)}\n\n")

    c = McpClient(mcp_settings(), transport=httpx.MockTransport(handler))
    out = c.create_draft(["a@example.com"], "Pulse", "body")
    assert out["draft_id"] == "d1" and seen["auth"] == "Bearer tok"
    assert seen["body"]["method"] == "tools/call" and seen["body"]["params"]["name"] == "gmail_create_draft"


def test_mcp_tool_error_and_http_error():
    err = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"isError": True, "content": [{"type": "text", "text": "Document not allowed"}]},
    }
    c = McpClient(mcp_settings(), transport=httpx.MockTransport(lambda r: httpx.Response(200, json=err)))
    with pytest.raises(McpError, match="not allowed"):
        c.append_to_doc("doc", [{"type": "paragraph", "text": "x"}])
    c = McpClient(mcp_settings(), transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    with pytest.raises(McpError, match="401"):
        c.list_tools()


# --- approval gate (integration) ----------------------------------------------------


class FakeMcp:
    calls: list = []

    def append_to_doc(self, document, blocks):
        FakeMcp.calls.append(("docs", document))
        return {"status": "appended", "document_id": document}

    def create_draft(self, to, subject, body):
        FakeMcp.calls.append(("gmail", to))
        return {"status": "draft_created", "draft_id": "d1"}


class BrokenMcp:
    def append_to_doc(self, document, blocks):
        raise McpError("MCP server returned HTTP 502")


@pytest.fixture
def gate():
    engine = get_engine()
    try:
        with engine.connect() as c:
            c.execute(sa.text("select 1"))
    except Exception:
        pytest.skip("Local Postgres is not running")
    week = date(2001, 1, 1)  # a test-only week
    with engine.begin() as c:
        pid = c.execute(
            sa.insert(pulses)
            .values(week_start=week, body_md="x", word_count=1, status="pending_approval")
            .returning(pulses.c.id)
        ).scalar_one()
        eid = c.execute(
            sa.insert(explainers)
            .values(
                week_start=week,
                topic="t",
                bullets=["b"],
                links=["https://groww.in/a", "https://groww.in/b"],
                status="pending_approval",
            )
            .returning(explainers.c.id)
        ).scalar_one()
        ids = create_approvals(
            c,
            pulse_id=pid,
            explainer_id=eid,
            doc_target="doc-123",
            email_to="team@example.com",
            doc_blocks=[{"type": "paragraph", "text": "x"}],
            email_subject="s",
            email_body="b",
            explainer_preview={"title": "t"},
        )
    FakeMcp.calls = []
    yield engine, dict(zip(["docs", "gmail", "explainer"], ids, strict=True)), eid
    with engine.begin() as c:
        c.execute(sa.delete(approvals).where(approvals.c.pulse_id == pid))
        c.execute(sa.delete(explainers).where(explainers.c.id == eid))
        c.execute(sa.delete(pulses).where(pulses.c.id == pid))


def statuses(engine, ids):
    with engine.connect() as c:
        return {
            r.action_type: r.status for r in c.execute(sa.select(approvals).where(approvals.c.id.in_(ids.values())))
        }


def test_nothing_runs_before_approval_and_each_approval_runs_only_itself(gate):
    engine, ids, eid = gate
    assert statuses(engine, ids) == {"docs_append": "pending", "gmail_draft": "pending", "explainer_publish": "pending"}
    assert FakeMcp.calls == []  # creating approvals writes nothing anywhere
    out = decide(engine, ids["docs"], True, FakeMcp)
    assert out["status"] == "executed" and FakeMcp.calls == [("docs", "doc-123")]
    assert statuses(engine, ids) == {
        "docs_append": "executed",
        "gmail_draft": "pending",
        "explainer_publish": "pending",
    }
    with pytest.raises(ApprovalError) as e:
        decide(engine, ids["docs"], True, FakeMcp)  # no double run
    assert e.value.status == 409
    decide(engine, ids["gmail"], False, FakeMcp)
    assert FakeMcp.calls == [("docs", "doc-123")]  # a rejected email never reaches Gmail
    decide(engine, ids["explainer"], True, FakeMcp)
    with engine.connect() as c:
        ex = c.execute(sa.select(explainers).where(explainers.c.id == eid)).one()
    assert ex.status == "approved" and ex.indexed_at is None  # the indexer picks it up


def test_failed_mcp_call_is_recorded(gate):
    engine, ids, _ = gate
    out = decide(engine, ids["docs"], True, BrokenMcp)
    assert out["status"] == "failed" and "502" in out["result"]["error"]
    assert statuses(engine, ids)["gmail_draft"] == "pending"


def test_retry_runs_only_a_failed_approval_and_only_that_one(gate):
    engine, ids, _ = gate
    with pytest.raises(ApprovalError) as e:
        retry(engine, ids["docs"], FakeMcp)  # pending: approve it, don't retry it
    assert e.value.status == 409
    decide(engine, ids["docs"], True, BrokenMcp)  # e.g. the Google sign-in had expired
    out = retry(engine, ids["docs"], BrokenMcp)
    assert out["status"] == "failed" and len(out["result"]["earlier_errors"]) == 1
    out = retry(engine, ids["docs"], FakeMcp)
    assert out["status"] == "executed" and len(out["result"]["earlier_errors"]) == 2
    assert FakeMcp.calls == [("docs", "doc-123")]  # only this action ran, once
    assert statuses(engine, ids) == {
        "docs_append": "executed",
        "gmail_draft": "pending",
        "explainer_publish": "pending",
    }
    with pytest.raises(ApprovalError) as e:
        retry(engine, ids["docs"], FakeMcp)  # executed: no second run
    assert e.value.status == 409
    with pytest.raises(ApprovalError) as e:
        retry(engine, 999_999_999, FakeMcp)
    assert e.value.status == 404


def test_retry_fills_a_missing_target_from_settings(gate):
    engine, ids, _ = gate
    with engine.begin() as c:  # as if the week ran before PULSE_EMAIL_TO was set
        c.execute(
            sa.update(approvals)
            .where(approvals.c.id == ids["gmail"])
            .values(status="failed", target="(PULSE_EMAIL_TO not set)",
                    payload={"to": [], "subject": "s", "body": "b"}, result={"error": "PULSE_EMAIL_TO is not set"})
        )  # fmt: skip
    s = get_settings().model_copy(update={"pulse_email_to": "team@example.com"})
    out = retry(engine, ids["gmail"], FakeMcp, settings=s)
    assert out["status"] == "executed" and FakeMcp.calls == [("gmail", ["team@example.com"])]
    with engine.connect() as c:
        assert c.execute(sa.select(approvals.c.target).where(approvals.c.id == ids["gmail"])).scalar_one() == (
            "team@example.com"
        )


def test_source_markers_are_removed_from_bullets():
    from desk.weekly.explainer import clean_bullet

    assert clean_bullet("A daily charge of 0.05% applies (E3)") == "A daily charge of 0.05% applies"
    assert clean_bullet("Withdrawals take up to 1 working day [E1, E4].") == "Withdrawals take up to 1 working day."
