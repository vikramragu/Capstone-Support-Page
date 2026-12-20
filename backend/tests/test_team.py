"""The Team page endpoints (phase 8), against the local database."""

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

import desk.api.team as team_api
from desk.api.auth import StaffUser, require_staff
from desk.api.main import app
from desk.config import Settings
from desk.db import get_engine
from desk.db.schema import staff_members

pytestmark = pytest.mark.integration
EMAILS = ["new.person@yahoo.com", "second@test.example"]


@pytest.fixture
def client(monkeypatch):
    try:
        with get_engine().connect() as c:
            c.execute(sa.select(staff_members.c.email).limit(1)).all()
    except Exception:
        pytest.skip("Local Postgres with the staff_members table is not running (alembic upgrade head)")
    s = Settings(_env_file=None, staff_owner="owner@example.com")
    monkeypatch.setattr(team_api, "get_settings", lambda: s)
    who = {"user": StaffUser("owner@example.com", "admin")}
    app.dependency_overrides[require_staff] = lambda: who["user"]
    with get_engine().begin() as c:
        c.execute(sa.delete(staff_members).where(staff_members.c.email.in_(EMAILS)))
    yield TestClient(app), who
    app.dependency_overrides.pop(require_staff, None)
    with get_engine().begin() as c:
        c.execute(sa.delete(staff_members).where(staff_members.c.email.in_(EMAILS)))


def test_admin_adds_changes_and_removes_a_member(client):
    c, _ = client
    assert c.post("/staff/team", json={"email": " New.Person@Yahoo.com ", "role": "viewer"}).status_code == 201
    listed = c.get("/staff/team").json()
    assert listed["owner"] == "owner@example.com" and listed["can_manage"]
    row = next(m for m in listed["members"] if m["email"] == "new.person@yahoo.com")
    assert row["role"] == "viewer" and row["added_by"] == "owner@example.com"
    assert c.post("/staff/team", json={"email": "new.person@yahoo.com", "role": "admin"}).status_code == 409
    assert c.patch("/staff/team/new.person@yahoo.com", json={"role": "approver"}).json()["role"] == "approver"
    assert c.delete("/staff/team/new.person@yahoo.com").status_code == 200
    assert c.delete("/staff/team/new.person@yahoo.com").status_code == 404


def test_bad_input_and_the_owner_are_refused(client):
    c, _ = client
    assert c.post("/staff/team", json={"email": "not-an-email", "role": "viewer"}).status_code == 422
    assert c.post("/staff/team", json={"email": "second@test.example", "role": "boss"}).status_code == 422
    assert c.post("/staff/team", json={"email": "OWNER@example.com", "role": "viewer"}).status_code == 409
    assert c.delete("/staff/team/owner@example.com").status_code == 409


def test_only_admins_manage_and_nobody_removes_themselves(client):
    c, who = client
    c.post("/staff/team", json={"email": "second@test.example", "role": "admin"})
    who["user"] = StaffUser("second@test.example", "admin")
    assert c.delete("/staff/team/second@test.example").status_code == 409  # not yourself
    who["user"] = StaffUser("second@test.example", "approver")
    assert c.get("/staff/team").json()["can_manage"] is False  # may look
    assert c.post("/staff/team", json={"email": "new.person@yahoo.com", "role": "viewer"}).status_code == 403
    assert c.patch("/staff/team/second@test.example", json={"role": "admin"}).status_code == 403
