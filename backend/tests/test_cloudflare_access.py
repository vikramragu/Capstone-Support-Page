"""Team page -> Cloudflare Access policy sync (phase 8), against a fake Cloudflare API."""

import json

import httpx
import pytest

import desk.api.cloudflare_access as cfa
from desk.config import Settings

POLICY = {
    "id": "pol-1",
    "uid": "pol-1",
    "created_at": "x",
    "updated_at": "x",
    "reusable": True,
    "app_count": 1,
    "name": "Allowed Staff",
    "decision": "allow",
    "include": [{"email": {"email": "owner@example.com"}}],
    "exclude": [],
    "require": [],
    "session_duration": "24h",
}


@pytest.fixture
def cloudflare(monkeypatch):
    s = Settings(_env_file=None, cloudflare_account_id="acc", cf_access_api_token="tok", cf_access_policy_id="pol-1")
    monkeypatch.setattr(cfa, "get_settings", lambda: s)
    state = {"policy": json.loads(json.dumps(POLICY)), "puts": []}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer tok"
        assert request.url.path == "/client/v4/accounts/acc/access/policies/pol-1"
        if request.method == "GET":
            return httpx.Response(200, json={"success": True, "result": state["policy"]})
        body = json.loads(request.content)
        state["puts"].append(body)
        state["policy"] = {**state["policy"], **body}
        return httpx.Response(200, json={"success": True, "result": state["policy"]})

    return httpx.Client(transport=httpx.MockTransport(handler)), state


def test_add_and_remove_keep_the_rest_of_the_policy(cloudflare):
    client, state = cloudflare
    assert cfa.update("Alice@Yahoo.com", add=True, client=client) == "added"
    sent = state["puts"][-1]
    assert {"email": {"email": "alice@yahoo.com"}} in sent["include"]
    assert {"email": {"email": "owner@example.com"}} in sent["include"]
    assert sent["name"] == "Allowed Staff" and sent["session_duration"] == "24h"
    assert "id" not in sent and "created_at" not in sent  # read-only fields aren't sent back
    assert cfa.update("alice@yahoo.com", add=True, client=client) == "unchanged"
    assert cfa.update("alice@yahoo.com", add=False, client=client) == "removed"
    assert state["policy"]["include"] == [{"email": {"email": "owner@example.com"}}]


def test_never_empties_the_policy_and_never_raises(cloudflare, monkeypatch):
    client, _ = cloudflare
    assert cfa.update("owner@example.com", add=False, client=client).startswith("failed")
    broken = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403, json={"success": False})))
    assert cfa.update("bob@x.com", add=True, client=broken).startswith("failed")


def test_off_unless_configured(monkeypatch):
    monkeypatch.setattr(cfa, "get_settings", lambda: Settings(_env_file=None))
    assert not cfa.enabled() and cfa.update("a@b.com", add=True) == "skipped"
