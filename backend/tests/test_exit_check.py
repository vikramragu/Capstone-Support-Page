"""Phase 1 exit check (implementation-plan.md): a request containing a PAN leaves
no trace of the PAN in logs, the database or outgoing calls.

Needs the local stack:  docker compose -f infra/docker-compose.yml --env-file .env up -d
"""

import io
import json
import logging
import uuid

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from qdrant_client import models

from desk.clients import EmbeddingClient
from desk.clients.vectors import VectorPoint, upsert
from desk.config import Settings, get_settings
from desk.db import get_engine
from desk.db.schema import questions
from desk.guard import redact_text
from desk.guard.logging_filter import PIIRedactingFilter
from desk.intake import accept_question
from desk.vector import admin_client, read_only_client

pytestmark = pytest.mark.integration

PAN = "ABCPE1234F"
AADHAAR = "2345 6789 0123"
OTP = "482913"
ACCOUNT = "50100123456789"
SECRETS = [PAN, "ABCPE 1234 F", "234567890123", AADHAAR, OTP, ACCOUNT]


@pytest.fixture(scope="module")
def engine():
    eng = get_engine()
    try:
        with eng.connect() as c:
            c.execute(sa.text("select 1"))
    except Exception:
        pytest.skip("Local Postgres is not running")
    return eng


@pytest.fixture
def root_log():
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.addFilter(PIIRedactingFilter())
    root = logging.getLogger()
    root.addHandler(handler)
    old = root.level
    root.setLevel(logging.DEBUG)
    yield buf
    root.removeHandler(handler)
    root.setLevel(old)


def _db_contains(engine, needle: str) -> list[str]:
    """Search every text-like column of every table for ``needle``."""
    hits = []
    with engine.connect() as conn:
        cols = conn.execute(
            sa.text(
                "select table_name, column_name from information_schema.columns "
                "where table_schema='public' and data_type in ('text','jsonb','ARRAY','character varying')"
            )
        ).all()
        for table, column in cols:
            n = conn.execute(
                sa.text(f'select count(*) from "{table}" where "{column}"::text like :n'), {"n": f"%{needle}%"}
            ).scalar_one()
            if n:
                hits.append(f"{table}.{column}")
    return hits


def test_pan_leaves_no_trace(engine, root_log):
    sent: list[httpx.Request] = []

    def cloudflare(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        texts = json.loads(request.content)["text"]
        return httpx.Response(200, json={"success": True, "result": {"data": [[0.1] * 1024 for _ in texts]}})

    s = Settings(cloudflare_account_id="acc", cloudflare_api_token="test")
    embedder = EmbeddingClient(s, transport=httpx.MockTransport(cloudflare))
    qdrant = admin_client()
    session = f"exit-check-{uuid.uuid4()}"
    raw = (
        f"Hi, my PAN is {PAN}, again PAN ABCPE 1234 F, aadhaar {AADHAAR}, "
        f"OTP {OTP}, a/c {ACCOUNT}. What is the exit load of HDFC Mid Cap Fund?"
    )

    # A library logging the raw text by mistake must still be redacted.
    logging.getLogger("some.library").warning("raw body: %s", raw)
    accepted = accept_question(raw, session_id=session, engine=engine, embedder=embedder, qdrant=qdrant)

    try:
        # 1. Logs
        logs = root_log.getvalue()
        assert logs, "expected log output"
        for secret in SECRETS:
            assert secret not in logs, f"{secret!r} found in logs"

        # 2. Database (every text column of every table)
        for secret in SECRETS:
            assert _db_contains(engine, secret) == [], f"{secret!r} found in the database"
        with engine.connect() as c:
            row = c.execute(sa.select(questions).where(questions.c.session_id == session)).one()
        assert "exit load of HDFC Mid Cap Fund" in row.text_redacted  # the question survives
        assert set(row.pii_types) == {"PAN", "AADHAAR", "OTP", "ACCOUNT_NUMBER"}

        # 3. Outgoing calls
        assert sent, "expected an embedding call"
        bodies = " ".join(r.content.decode() for r in sent)
        for secret in SECRETS:
            assert secret not in bodies, f"{secret!r} sent to Cloudflare"

        # 4. Qdrant payload
        point = qdrant.retrieve("questions", ids=[str(accepted.id)], with_payload=True)[0]
        for secret in SECRETS:
            assert secret not in json.dumps(point.payload)
    finally:
        qdrant.delete("questions", points_selector=models.PointIdsList(points=[str(accepted.id)]))
        with engine.begin() as c:
            c.execute(sa.delete(questions).where(questions.c.session_id == session))


def test_backend_key_cannot_write_to_qdrant():
    """The backend's read-only key must not be able to write (architecture.md 3)."""
    ro = read_only_client()
    with pytest.raises(Exception) as e:
        upsert(
            ro,
            "questions",
            [
                VectorPoint(
                    id=uuid.uuid4(), vector=[0.1] * get_settings().embedding_dim, text=redact_text("test"), payload={}
                )
            ],
        )
    assert "403" in str(e.value) or "Forbidden" in str(e.value)


def test_health_endpoint(engine):
    from desk.api.main import app

    body = TestClient(app).get("/health").json()
    assert body == {"postgres": "ok", "qdrant": "ok", "ok": True}
