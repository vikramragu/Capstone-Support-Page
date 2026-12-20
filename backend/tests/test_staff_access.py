"""Staff sign-in through Cloudflare Access (phase 8): the backend trusts only a correctly
signed Access token for this application, and roles come from STAFF_APPROVERS."""

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

import desk.api.auth as auth
from desk.config import Settings

TEAM = "https://capstone-desk.cloudflareaccess.com"
AUD = "test-audience-tag"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(email="alice@yahoo.com", aud=AUD, iss=TEAM, key=KEY, exp_in=600):
    now = int(time.time())
    claims = {"email": email, "aud": [aud], "iss": iss, "iat": now, "exp": now + exp_in}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def cloudflare(monkeypatch):
    s = Settings(_env_file=None, staff_auth="cloudflare", cf_access_team_domain=TEAM, cf_access_aud=AUD)
    monkeypatch.setattr(auth, "get_settings", lambda: s)
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=KEY.public_key()))
    monkeypatch.setattr(auth, "_jwks", lambda team: keys)
    return s


def test_valid_access_token_gives_the_email(cloudflare):
    user = auth.require_staff(authorization=None, cf_access_jwt_assertion=token(email="Alice@Yahoo.com"))
    assert user.email == "alice@yahoo.com" and user.can_approve


@pytest.mark.parametrize(
    "bad",
    [
        None,  # straight to the Railway address: no token at all
        "not-a-token",
        token(key=OTHER_KEY),  # forged: signed with someone else's key
        token(aud="another-app"),  # a token for a different Access application
        token(iss="https://evil.cloudflareaccess.com"),
        token(exp_in=-60),  # expired
    ],
)
def test_anything_but_a_valid_token_is_refused(cloudflare, bad):
    with pytest.raises(HTTPException) as e:
        auth.require_staff(authorization=None, cf_access_jwt_assertion=bad)
    assert e.value.status_code == 401


def test_password_and_its_tokens_are_not_accepted_in_cloudflare_mode(cloudflare, monkeypatch):
    with pytest.raises(HTTPException) as e:
        auth.check_password(SimpleNamespace(client=None, headers={}), "anything")
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        auth.require_staff(authorization="Bearer some.password.token", cf_access_jwt_assertion=None)
    assert e.value.status_code == 401


def test_only_listed_approvers_may_change_things(cloudflare):
    cloudflare.staff_approvers = ["boss@company.com"]
    viewer = auth.require_staff(authorization=None, cf_access_jwt_assertion=token(email="alice@yahoo.com"))
    assert not viewer.can_approve
    with pytest.raises(HTTPException) as e:
        auth.require_approver(viewer)
    assert e.value.status_code == 403
    boss = auth.require_staff(authorization=None, cf_access_jwt_assertion=token(email="BOSS@company.com"))
    assert auth.require_approver(boss).email == "boss@company.com"


def test_not_configured_is_a_clear_error(monkeypatch):
    s = Settings(_env_file=None, staff_auth="cloudflare")
    monkeypatch.setattr(auth, "get_settings", lambda: s)
    with pytest.raises(HTTPException) as e:
        auth.require_staff(authorization=None, cf_access_jwt_assertion=token())
    assert e.value.status_code == 503
