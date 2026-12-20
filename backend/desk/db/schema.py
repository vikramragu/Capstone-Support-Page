"""Postgres schema: the source of truth (architecture.md section 6).

Rules that shape these tables:
- Every fact keeps its source link and dates (sources panel, "last updated" footer).
- Old fact values are kept as history (``is_current = false``), never overwritten.
- Text from visitors is stored only after the PII guard (columns named ``*_redacted``).
- Reviews never store reviewer names or images.
- Evaluation traffic is tagged (``is_eval``) so it never becomes a trusted answer,
  never counts toward repeated questions and never feeds the pulse (edge case RQ-08).
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

metadata = sa.MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)


def _uuid_pk() -> sa.Column:
    return sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _created() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


# --- Funds -------------------------------------------------------------------------

schemes = sa.Table(
    "schemes",
    metadata,
    sa.Column("scheme_code", sa.Integer, primary_key=True, comment="AMFI code, Direct Plan Growth Option"),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("amfi_name", sa.Text, nullable=False, comment="Exact scheme name in AMFI's NAV and TER files"),
    sa.Column("category", sa.Text, nullable=False),
    sa.Column(
        "aliases",
        ARRAY(sa.Text),
        nullable=False,
        server_default="{}",
        comment="Former and informal names, e.g. 'HDFC Top 100 Fund'",
    ),
    sa.Column("groww_url", sa.Text),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
)

nav_latest = sa.Table(
    "nav_latest",
    metadata,
    sa.Column("amfi_code", sa.Integer, primary_key=True, comment="Any plan/option of one of the 20 schemes"),
    sa.Column("scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code"), nullable=False),
    sa.Column("plan", sa.Text, nullable=False, comment="Direct or Regular"),
    sa.Column("option", sa.Text, nullable=False, comment="Growth or IDCW"),
    sa.Column("isin_growth", sa.Text),
    sa.Column("isin_reinvest", sa.Text),
    sa.Column("nav", sa.Numeric(18, 4), nullable=False),
    sa.Column("nav_date", sa.Date, nullable=False),
    sa.Column("source_url", sa.Text, nullable=False),
    sa.Column("last_checked", sa.DateTime(timezone=True), nullable=False),
    sa.Column(
        "status", sa.Text, nullable=False, server_default="live", comment="live or flagged (Groww vs AMFI mismatch)"
    ),
)

ter_daily = sa.Table(
    "ter_daily",
    metadata,
    sa.Column("scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code"), primary_key=True),
    sa.Column("ter_date", sa.Date, primary_key=True),
    sa.Column("plan", sa.Text, primary_key=True, comment="direct or regular"),
    sa.Column("base", sa.Numeric(8, 4)),
    sa.Column("brokerage", sa.Numeric(8, 4)),
    sa.Column("transaction_cost", sa.Numeric(8, 4)),
    sa.Column("statutory_levies", sa.Numeric(8, 4)),
    sa.Column("total", sa.Numeric(8, 4), nullable=False),
    sa.Column("source_url", sa.Text, nullable=False),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    comment="AMFI daily TER, kept so Groww's value can be checked against AMFI for the same date",
)

fund_facts = sa.Table(
    "fund_facts",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code"), nullable=False),
    sa.Column(
        "fact_type",
        sa.Text,
        nullable=False,
        comment="expense_ratio_total, expense_ratio_base, exit_load, min_sip, min_lumpsum, "
        "lock_in_months, benchmark, fund_manager, risk_level, objective",
    ),
    sa.Column("value_text", sa.Text, nullable=False, comment="As written by the source"),
    sa.Column("value_num", sa.Numeric(18, 4), comment="Parsed number where there is one"),
    sa.Column("unit", sa.Text),
    sa.Column("as_of", sa.Date, comment="Date the source states for this value"),
    sa.Column("source", sa.Text, nullable=False, comment="amfi or groww"),
    sa.Column("source_url", sa.Text, nullable=False),
    sa.Column("last_checked", sa.DateTime(timezone=True), nullable=False),
    sa.Column("status", sa.Text, nullable=False, server_default="live", comment="live, flagged or stale"),
    sa.Column("is_current", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("superseded_at", sa.DateTime(timezone=True)),
    _created(),
    sa.CheckConstraint("status in ('live','flagged','stale')", name="status"),
    sa.CheckConstraint("source in ('amfi','groww')", name="source"),
)
sa.Index(
    "uq_fund_facts_current",
    fund_facts.c.scheme_code,
    fund_facts.c.fact_type,
    unique=True,
    postgresql_where=fund_facts.c.is_current,
)

fact_checks = sa.Table(
    "fact_checks",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code"), nullable=False),
    sa.Column("fact_type", sa.Text, nullable=False),
    sa.Column("compared_for_date", sa.Date),
    sa.Column("source_a", sa.Text, nullable=False),
    sa.Column("value_a", sa.Text),
    sa.Column("source_b", sa.Text, nullable=False),
    sa.Column("value_b", sa.Text),
    sa.Column("result", sa.Text, nullable=False, comment="match, mismatch, unreadable or unofficial_label"),
    sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("resolved_at", sa.DateTime(timezone=True)),
    sa.Column("resolution", sa.Text),
)

platform_charges = sa.Table(
    "platform_charges",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("charge_name", sa.Text, nullable=False),
    sa.Column("segment", sa.Text, nullable=False),
    sa.Column("value_text", sa.Text, nullable=False),
    sa.Column("unit", sa.Text),
    sa.Column("condition", sa.Text),
    sa.Column("source_url", sa.Text, nullable=False),
    sa.Column("last_checked", sa.DateTime(timezone=True), nullable=False),
    sa.Column("is_current", sa.Boolean, nullable=False, server_default=sa.true()),
)

# --- Help pages (the text lives here; Qdrant holds only vectors) -------------------

help_articles = sa.Table(
    "help_articles",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("url", sa.Text, nullable=False, unique=True),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("section", sa.Text, comment="From the URL path, e.g. mutual-funds"),
    sa.Column("category", sa.Text, comment="Help Center category, e.g. mf-sip; MOSTASKEDFAQ marks Most Asked"),
    sa.Column("kind", sa.Text, nullable=False, server_default="help", comment="help or pricing"),
    sa.Column("body_text", sa.Text, nullable=False),
    sa.Column("content_hash", sa.Text, nullable=False),
    sa.Column("source_priority", sa.Integer, nullable=False, server_default="100"),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_checked", sa.DateTime(timezone=True), nullable=False),
)

help_chunks = sa.Table(
    "help_chunks",
    metadata,
    sa.Column(
        "chunk_id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
        comment="Same id as the Qdrant point",
    ),
    sa.Column("article_id", sa.BigInteger, sa.ForeignKey("help_articles.id", ondelete="CASCADE"), nullable=False),
    sa.Column("chunk_index", sa.Integer, nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("token_count", sa.Integer),
    sa.UniqueConstraint("article_id", "chunk_index", name="article_chunk"),
)

source_excluded = sa.Table(
    "source_excluded",
    metadata,
    sa.Column("url", sa.Text, primary_key=True),
    sa.Column("reason", sa.Text, nullable=False),
    _created(),
)

edu_links = sa.Table(
    "edu_links",
    metadata,
    sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
    sa.Column("url", sa.Text, nullable=False, unique=True),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("used_when", sa.Text, nullable=False),
    sa.Column("last_checked", sa.DateTime(timezone=True)),
)

# --- Weekly loop -------------------------------------------------------------------

reviews = sa.Table(
    "reviews",
    metadata,
    sa.Column("review_id", sa.Text, primary_key=True),
    sa.Column("content_redacted", sa.Text, nullable=False),
    sa.Column("score", sa.SmallInteger),
    sa.Column("thumbs_up", sa.Integer),
    sa.Column("app_version", sa.Text),
    sa.Column("review_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("word_count", sa.Integer, nullable=False),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
)

themes = sa.Table(
    "themes",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("week_start", sa.Date, nullable=False, comment="Monday, IST"),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("summary", sa.Text),
    sa.Column("review_count", sa.Integer, nullable=False, server_default="0"),
    sa.Column("rank", sa.SmallInteger),
    _created(),
)

review_clusters = sa.Table(
    "review_clusters",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("week_start", sa.Date, nullable=False),
    sa.Column("label", sa.Text, comment="Name given by the Pulse Agent"),
    sa.Column("theme_id", sa.BigInteger, sa.ForeignKey("themes.id"), comment="Null when left out (no clear topic)"),
    _created(),
)

review_cluster_members = sa.Table(
    "review_cluster_members",
    metadata,
    sa.Column("cluster_id", sa.BigInteger, sa.ForeignKey("review_clusters.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("review_id", sa.Text, sa.ForeignKey("reviews.review_id"), primary_key=True),
)

pulses = sa.Table(
    "pulses",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("week_start", sa.Date, nullable=False, unique=True),
    sa.Column("body_md", sa.Text, nullable=False),
    sa.Column("word_count", sa.Integer, nullable=False),
    sa.Column(
        "status", sa.Text, nullable=False, server_default="draft", comment="draft, pending_approval, approved, rejected"
    ),
    sa.Column(
        "details",
        JSONB,
        comment="The pulse's parts for the staff screen: headline, themes with quotes, repeated questions, "
        "actions, review counts, fetch status",
    ),
    _created(),
)

explainers = sa.Table(
    "explainers",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("week_start", sa.Date, nullable=False),
    sa.Column("topic", sa.Text, nullable=False),
    sa.Column("bullets", JSONB, nullable=False),
    sa.Column("links", ARRAY(sa.Text), nullable=False),
    sa.Column(
        "evidence_ids",
        JSONB,
        nullable=False,
        server_default="[]",
        comment="Goes stale when any of this evidence changes (RG-04)",
    ),
    sa.Column(
        "status",
        sa.Text,
        nullable=False,
        server_default="draft",
        comment="draft, pending_approval, approved, rejected, stale",
    ),
    sa.Column("approved_at", sa.DateTime(timezone=True)),
    sa.Column("indexed_at", sa.DateTime(timezone=True), comment="Set by the Qdrant indexer"),
    _created(),
)

approvals = sa.Table(
    "approvals",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("action_type", sa.Text, nullable=False, comment="docs_append or gmail_draft"),
    sa.Column("target", sa.Text, nullable=False, comment="Document id or e-mail recipient"),
    sa.Column("payload", JSONB, nullable=False, comment="Exactly what will be written"),
    sa.Column("pulse_id", sa.BigInteger, sa.ForeignKey("pulses.id")),
    sa.Column("explainer_id", sa.BigInteger, sa.ForeignKey("explainers.id")),
    sa.Column(
        "status",
        sa.Text,
        nullable=False,
        server_default="pending",
        comment="pending, approved, rejected, executed, failed",
    ),
    sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("decided_at", sa.DateTime(timezone=True)),
    sa.Column("decided_by", sa.Text, comment="Staff email from Cloudflare Access, or 'staff'"),
    sa.Column("executed_at", sa.DateTime(timezone=True)),
    sa.Column("result", JSONB),
)

# --- Response loop -----------------------------------------------------------------

question_groups = sa.Table(
    "question_groups",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("week_start", sa.Date, nullable=False),
    sa.Column(
        "scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code"), comment="Part of the group key (RQG-03)"
    ),
    sa.Column("canonical_text", sa.Text, nullable=False),
    sa.Column(
        "count",
        sa.Integer,
        nullable=False,
        server_default="0",
        comment="Typed questions only, once per session (RQG-01, FE-12)",
    ),
    sa.Column("surfaced_in_pulse_id", sa.BigInteger, sa.ForeignKey("pulses.id")),
)

questions = sa.Table(
    "questions",
    metadata,
    _uuid_pk(),
    sa.Column("session_id", sa.Text, nullable=False),
    sa.Column("text_redacted", sa.Text, nullable=False),
    sa.Column(
        "pii_types",
        ARRAY(sa.Text),
        nullable=False,
        server_default="{}",
        comment="Which PII types were redacted, never the values",
    ),
    sa.Column("scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code")),
    sa.Column("intent", sa.Text),
    sa.Column("group_id", sa.BigInteger, sa.ForeignKey("question_groups.id")),
    sa.Column(
        "is_tap", sa.Boolean, nullable=False, server_default=sa.false(), comment="Came from a suggested-question chip"
    ),
    sa.Column("is_eval", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("indexed_at", sa.DateTime(timezone=True), comment="Set by the Qdrant indexer"),
    _created(),
)

replies = sa.Table(
    "replies",
    metadata,
    _uuid_pk(),
    sa.Column("question_id", UUID(as_uuid=True), sa.ForeignKey("questions.id"), nullable=False),
    sa.Column(
        "reply_type",
        sa.Text,
        nullable=False,
        comment="fact, how_to, charges, advice_refusal, not_covered, clarify, busy",
    ),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("citation_url", sa.Text),
    sa.Column("last_updated", sa.Date),
    sa.Column("routing_note", JSONB, nullable=False, server_default="{}"),
    sa.Column("reviewer_flags", JSONB, nullable=False, server_default="[]"),
    sa.Column("evidence_ids", JSONB, nullable=False, server_default="[]"),
    sa.Column(
        "review_status",
        sa.Text,
        nullable=False,
        server_default="sent_not_reviewed",
        comment="sent_not_reviewed, approved, edited, rejected",
    ),
    sa.Column("edited_text", sa.Text),
    sa.Column(
        "version", sa.Integer, nullable=False, server_default="1", comment="Bumped on every staff action (RQ-01)"
    ),
    sa.Column("reviewed_at", sa.DateTime(timezone=True)),
    sa.Column("reviewed_by", sa.Text, comment="Staff email from Cloudflare Access, or 'staff'"),
    sa.Column("is_eval", sa.Boolean, nullable=False, server_default=sa.false()),
    _created(),
)

trusted_answers = sa.Table(
    "trusted_answers",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("source_reply_id", UUID(as_uuid=True), sa.ForeignKey("replies.id"), nullable=False),
    sa.Column("question_text", sa.Text, nullable=False),
    sa.Column("answer_text", sa.Text, nullable=False),
    sa.Column("citation_url", sa.Text),
    sa.Column("scheme_code", sa.Integer, sa.ForeignKey("schemes.scheme_code")),
    sa.Column("evidence_ids", JSONB, nullable=False, server_default="[]"),
    sa.Column("status", sa.Text, nullable=False, server_default="active", comment="active or stale"),
    sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("indexed_at", sa.DateTime(timezone=True), comment="Set by the Qdrant indexer"),
)

suggested_questions = sa.Table(
    "suggested_questions",
    metadata,
    sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("category", sa.Text, nullable=False, comment="fund_facts, how_to or charges"),
    sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
)

gap_log = sa.Table(
    "gap_log",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("question_id", UUID(as_uuid=True), sa.ForeignKey("questions.id"), nullable=False),
    sa.Column("text_redacted", sa.Text, nullable=False),
    sa.Column("searched", JSONB, nullable=False, server_default="[]"),
    sa.Column("reviewed", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("action", sa.Text),
    _created(),
)

# --- Monitoring and evaluation -----------------------------------------------------

agent_runs = sa.Table(
    "agent_runs",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("request_id", sa.Text, nullable=False),
    sa.Column("question_id", UUID(as_uuid=True), sa.ForeignKey("questions.id")),
    sa.Column("agent", sa.Text, nullable=False, comment="orchestrator, rag, response, reviewer, pulse"),
    sa.Column("step", sa.Text, nullable=False),
    sa.Column("model", sa.Text),
    sa.Column("input_redacted", sa.Text),
    sa.Column("tools", JSONB, nullable=False, server_default="[]"),
    sa.Column("evidence_ids", JSONB, nullable=False, server_default="[]"),
    sa.Column("gate_results", JSONB, nullable=False, server_default="{}"),
    sa.Column("tokens_in", sa.Integer),
    sa.Column("tokens_out", sa.Integer),
    sa.Column("latency_ms", sa.Integer),
    sa.Column("status", sa.Text, nullable=False, server_default="ok", comment="ok, retry, error, rate_limited"),
    sa.Column("error", sa.Text),
    sa.Column("is_eval", sa.Boolean, nullable=False, server_default=sa.false()),
    _created(),
)

staff_members = sa.Table(
    "staff_members",
    metadata,
    sa.Column("email", sa.Text, primary_key=True, comment="Lower case, as Cloudflare Access reports it"),
    sa.Column("role", sa.Text, nullable=False, comment="admin, approver or viewer"),
    sa.Column("added_by", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.CheckConstraint("role in ('admin', 'approver', 'viewer')", name="staff_role"),
)

eval_runs = sa.Table(
    "eval_runs",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("kind", sa.Text, nullable=False, comment="feasibility, edits, grounding, per_agent, retrieval"),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("finished_at", sa.DateTime(timezone=True)),
    sa.Column("totals", JSONB, nullable=False, server_default="{}"),
    sa.Column("notes", sa.Text),
)

eval_results = sa.Table(
    "eval_results",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("run_id", sa.BigInteger, sa.ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False),
    sa.Column("case_id", sa.Text, nullable=False),
    sa.Column("edge_case_id", sa.Text, comment="Id from edge-case.md, e.g. PII-12"),
    sa.Column("agent", sa.Text),
    sa.Column("passed", sa.Boolean, nullable=False),
    sa.Column("metrics", JSONB, nullable=False, server_default="{}"),
    sa.Column("details", JSONB, nullable=False, server_default="{}"),
)

job_runs = sa.Table(
    "job_runs",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("job", sa.Text, nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("finished_at", sa.DateTime(timezone=True)),
    sa.Column(
        "status",
        sa.Text,
        nullable=False,
        server_default="running",
        comment="running, ok, partial (some items failed) or failed (nothing stored)",
    ),
    sa.Column("summary", JSONB, nullable=False, server_default="{}"),
    sa.Column("error", sa.Text, comment="Redacted error text; staff see failed and partial runs"),
)
