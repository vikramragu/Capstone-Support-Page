"""Staff sign-in (architecture.md 3). Two modes, chosen by settings.staff_auth:

- "cloudflare" (phase 8): Cloudflare Access guards /staff and /api/staff on the Pages site
  (one-time PIN by email, only listed emails). The Pages Function forwards Access's signed
  token (Cf-Access-Jwt-Assertion); the backend checks its signature, audience, issuer and
  expiry, and uses the email in it. Calls without a valid token, for example straight to the
  Railway address, are refused.
- "password" (the fallback): one shared password, a signed token valid for 12 hours, sent in
  the Authorization header. Login is rate limited (AC-01)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from functools import lru_cache

import jwt
import sqlalchemy as sa
from fastapi import Depends, Header, HTTPException, Request

from desk.config import get_settings
from desk.db import get_engine
from desk.db.schema import staff_members
from desk.guard.chat_guard import RateLimiter

_login_limiter: RateLimiter | None = None


def _secret() -> bytes:
    s = get_settings()
    if not s.staff_token_secret or not s.staff_password:
        raise HTTPException(503, "Staff sign-in is not configured")
    return s.staff_token_secret.get_secret_value().encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def issue_token(now: float | None = None) -> tuple[str, int]:
    exp = int((time.time() if now is None else now) + get_settings().staff_token_hours * 3600)
    payload = _b64(json.dumps({"role": "staff", "exp": exp}).encode())
    sig = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}", exp


def verify_token(token: str) -> bool:
    try:
        payload, sig = token.split(".")
        expected = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return False
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data.get("role") == "staff" and data.get("exp", 0) > time.time()
    except Exception:
        return False


def client_key(request: Request) -> str:
    """The visitor's address for rate limits (AC-01, IN-04).

    Uvicorn runs with --proxy-headers and sets request.client from X-Forwarded-For.
    Railway's edge replaces any X-Forwarded-For the visitor sends and puts the real
    address first, then appends its own internal hop, which changes on every request
    (checked live in phase 7). So the header's last entry must not be used: it made
    every request look like a new visitor and the limits never applied."""
    return request.client.host if request.client else "unknown"


def check_password(request: Request, password: str) -> None:
    global _login_limiter
    s = get_settings()
    if s.staff_auth == "cloudflare":
        raise HTTPException(400, "Sign in with your email through Cloudflare Access instead.")
    if _login_limiter is None:
        _login_limiter = RateLimiter(s.login_per_minute, 10_000)
    if not _login_limiter.allow(f"login:{client_key(request)}"):
        raise HTTPException(429, "Too many sign-in attempts. Please wait a minute.")
    _secret()
    if not hmac.compare_digest(password.encode(), s.staff_password.get_secret_value().encode()):
        raise HTTPException(401, "Wrong password")


ROLES = ("viewer", "approver", "admin")


@dataclass(frozen=True)
class StaffUser:
    email: str
    role: str  # viewer, approver or admin

    @property
    def can_approve(self) -> bool:
        return self.role in ("approver", "admin")

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


@lru_cache
def _jwks(team_domain: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{team_domain}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)


def verify_access_token(token: str) -> str:
    """The email inside a valid Cloudflare Access token; raises on anything else."""
    s = get_settings()
    team = s.cf_access_team_domain.rstrip("/")
    if not team or not s.cf_access_aud:
        raise HTTPException(503, "Staff sign-in is not configured")
    key = _jwks(team).get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=s.cf_access_aud, issuer=team)
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise jwt.InvalidTokenError("no email in the token")
    return email


def role_of(email: str) -> str | None:
    """The owner is always an admin; everyone else needs a row on the Team page."""
    if email == get_settings().staff_owner.strip().lower():
        return "admin"
    with get_engine().connect() as conn:
        return conn.execute(sa.select(staff_members.c.role).where(staff_members.c.email == email)).scalar()


def require_staff(
    authorization: str | None = Header(default=None),
    cf_access_jwt_assertion: str | None = Header(default=None),
) -> StaffUser:
    """FastAPI dependency for every staff endpoint (AC-03)."""
    if get_settings().staff_auth == "cloudflare":
        if not cf_access_jwt_assertion:
            raise HTTPException(401, "Sign in required")
        try:
            email = verify_access_token(cf_access_jwt_assertion)
        except HTTPException:
            raise
        except Exception as exc:  # bad signature, wrong audience, expired, unreachable keys
            raise HTTPException(401, "Sign in again") from exc
        role = role_of(email)
        if role is None:
            raise HTTPException(403, "Your email isn't on the staff team yet. Ask an admin to add you.")
        return StaffUser(email=email, role=role)
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required")
    if not verify_token(authorization.split(" ", 1)[1]):
        raise HTTPException(401, "Sign in again")  # AC-02: expired or invalid
    return StaffUser(email="staff", role="admin")  # the shared password has no roles


def require_approver(user: StaffUser = Depends(require_staff)) -> StaffUser:
    """Approve, edit, reject and other changes: approvers and admins."""
    if not user.can_approve:
        raise HTTPException(403, "You can view the staff area, but not approve or change anything.")
    return user


def require_admin(user: StaffUser = Depends(require_staff)) -> StaffUser:
    """Managing the team: admins only."""
    if not user.is_admin:
        raise HTTPException(403, "Only an admin can manage the team.")
    return user
