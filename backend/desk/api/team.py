"""The Team page (phase 8): who may use the staff area, and what they may do.

Cloudflare Access checks that a person really owns their email (one-time PIN); this list then
decides whether they get in and with which role. Admins manage the list; the owner
(settings.staff_owner) is always an admin and is not on the list, so nobody can lock the team out.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from desk.api import cloudflare_access
from desk.api.auth import ROLES, StaffUser, require_admin, require_staff
from desk.config import get_settings
from desk.db import get_engine
from desk.db.schema import staff_members

router = APIRouter(prefix="/staff/team", tags=["staff"])

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Member(BaseModel):
    email: str
    role: str


class RoleChange(BaseModel):
    role: str


def _owner() -> str:
    return get_settings().staff_owner.strip().lower()


def _clean(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL.match(email) or len(email) > 254:
        raise HTTPException(422, "Enter a valid email address.")
    if email == _owner():
        raise HTTPException(409, "The owner is always an admin and can't be changed here.")
    return email


def _role(role: str) -> str:
    if role not in ROLES:
        raise HTTPException(422, "Role must be viewer, approver or admin.")
    return role


@router.get("")
def team(user: StaffUser = Depends(require_staff)) -> dict:
    with get_engine().connect() as conn:
        rows = conn.execute(sa.select(staff_members).order_by(staff_members.c.created_at)).all()
    members = [
        {"email": r.email, "role": r.role, "added_by": r.added_by, "added_at": r.created_at.isoformat()} for r in rows
    ]
    return {
        "owner": _owner() or None,
        "members": members,
        "can_manage": user.is_admin,
        "cloudflare_sync": cloudflare_access.enabled(),
    }


@router.post("", status_code=201)
def add(body: Member, user: StaffUser = Depends(require_admin)) -> dict:
    email, role = _clean(body.email), _role(body.role)
    with get_engine().begin() as conn:
        if conn.execute(sa.select(staff_members.c.email).where(staff_members.c.email == email)).first():
            raise HTTPException(409, "This email is already on the team. Change its role instead.")
        conn.execute(sa.insert(staff_members).values(email=email, role=role, added_by=user.email))
    return {"email": email, "role": role, "cloudflare": cloudflare_access.update(email, add=True)}


@router.patch("/{email}")
def change_role(email: str, body: RoleChange, user: StaffUser = Depends(require_admin)) -> dict:
    email, role = _clean(email), _role(body.role)
    with get_engine().begin() as conn:
        done = conn.execute(
            sa.update(staff_members)
            .where(staff_members.c.email == email)
            .values(role=role, updated_at=datetime.now(UTC))
            .returning(staff_members.c.email)
        ).first()
    if not done:
        raise HTTPException(404, "Not on the team.")
    return {"email": email, "role": role}


@router.delete("/{email}")
def remove(email: str, user: StaffUser = Depends(require_admin)) -> dict:
    email = _clean(email)
    if email == user.email:
        raise HTTPException(409, "You can't remove yourself. Ask another admin.")
    with get_engine().begin() as conn:
        done = conn.execute(
            sa.delete(staff_members).where(staff_members.c.email == email).returning(staff_members.c.email)
        ).first()
    if not done:
        raise HTTPException(404, "Not on the team.")
    return {"removed": email, "cloudflare": cloudflare_access.update(email, add=False)}
