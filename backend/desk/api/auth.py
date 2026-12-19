"""Staff sign-in (architecture.md 3): one shared password, a signed token valid for
12 hours, sent in the Authorization header. Login is rate limited (AC-01)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from fastapi import Header, HTTPException, Request

from desk.config import get_settings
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
    if _login_limiter is None:
        _login_limiter = RateLimiter(s.login_per_minute, 10_000)
    if not _login_limiter.allow(f"login:{client_key(request)}"):
        raise HTTPException(429, "Too many sign-in attempts. Please wait a minute.")
    _secret()
    if not hmac.compare_digest(password.encode(), s.staff_password.get_secret_value().encode()):
        raise HTTPException(401, "Wrong password")


def require_staff(authorization: str | None = Header(default=None)) -> None:
    """FastAPI dependency for every staff endpoint (AC-03)."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required")
    if not verify_token(authorization.split(" ", 1)[1]):
        raise HTTPException(401, "Sign in again")  # AC-02: expired or invalid
