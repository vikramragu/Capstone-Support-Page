"""Keep Cloudflare Access's "Allowed staff" policy in step with the Team page (phase 8).

When an admin adds a person on the Team page, their email is added to the policy's Include list,
so Cloudflare will send them a code; removing them takes it out again. Off unless
CF_ACCESS_API_TOKEN and CF_ACCESS_POLICY_ID are set. The Team page is still the source of truth:
if Cloudflare can't be updated, the change on the Team page stands and the admin is told to update
Cloudflare by hand.
"""

from __future__ import annotations

import logging

import httpx

from desk.config import get_settings

log = logging.getLogger("desk.access_sync")
API = "https://api.cloudflare.com/client/v4"
READ_ONLY = {"id", "uid", "created_at", "updated_at", "app_count", "reusable"}


def enabled() -> bool:
    s = get_settings()
    return bool(s.cf_access_api_token and s.cf_access_policy_id and s.cloudflare_account_id)


def _url() -> str:
    s = get_settings()
    return f"{API}/accounts/{s.cloudflare_account_id}/access/policies/{s.cf_access_policy_id}"


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {get_settings().cf_access_api_token.get_secret_value()}"}


def _emails(include: list[dict]) -> set[str]:
    return {str(r["email"]["email"]).lower() for r in include if isinstance(r.get("email"), dict)}


def update(email: str, add: bool, client: httpx.Client | None = None) -> str:
    """Add or remove one email on the policy. Returns "skipped", "added", "removed",
    "unchanged" or "failed: <reason>" and never raises."""
    if not enabled():
        return "skipped"
    email = email.lower()
    own = client is None
    client = client or httpx.Client(timeout=15)
    try:
        got = client.get(_url(), headers=_headers())
        got.raise_for_status()
        policy = got.json()["result"]
        include = list(policy.get("include") or [])
        present = email in _emails(include)
        if add == present:
            return "unchanged"
        if add:
            include.append({"email": {"email": email}})
        else:
            include = [
                r for r in include if not (isinstance(r.get("email"), dict) and r["email"]["email"].lower() == email)
            ]
        if not include:
            return "failed: refusing to leave the policy with no one in it"
        body = {k: v for k, v in policy.items() if k not in READ_ONLY}
        body["include"] = include
        put = client.put(_url(), headers=_headers(), json=body)
        put.raise_for_status()
        log.info("Cloudflare Access policy updated: %s one email", "added" if add else "removed")
        return "added" if add else "removed"
    except Exception as exc:  # the Team page change stands; the admin is told
        log.warning("Cloudflare Access policy not updated: %s", type(exc).__name__)
        return f"failed: {type(exc).__name__}"
    finally:
        if own:
            client.close()
