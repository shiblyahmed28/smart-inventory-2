import base64
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from django.db import connection
from rest_framework.test import APIClient

from core.accounts import services
from core.accounts.models import User
from core.accounts.tests import jwt_helpers

pytestmark = pytest.mark.django_db
ME = "/api/v1/me/"


def bearer(token: str) -> APIClient:
    client = APIClient(raise_request_exception=False)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def assert_401(res):
    assert res.status_code == 401, res.content
    assert res.json()["error"]["code"] == "not_authenticated"
    assert res["WWW-Authenticate"].startswith("Bearer")


# ---- rejected tokens ------------------------------------------------------------------------------------------
def test_no_token_is_401(api_client):
    assert_401(api_client.get(ME))


@pytest.mark.parametrize("header", ["Bearer", "Bearer a b", "Basic dXNlcjpwYXNz", "Bearer not.a.jwt", "Bearer \xff"])
def test_malformed_authorization_header_is_401(api_client, header):
    api_client.credentials(HTTP_AUTHORIZATION=header)
    assert_401(api_client.get(ME))


def test_expired_token_is_401():
    assert_401(bearer(jwt_helpers.make_token(expires_in=-120)).get(ME))


def test_token_expired_within_skew_is_still_accepted():
    assert bearer(jwt_helpers.make_token(expires_in=-10)).get(ME).status_code == 200  # 30 s leeway


def test_token_not_yet_valid_is_401():
    assert_401(bearer(jwt_helpers.make_token(not_before_in=3600)).get(ME))


def test_wrong_issuer_is_401():
    assert_401(bearer(jwt_helpers.make_token(issuer="http://evil.example/realms/smart-inventory")).get(ME))


@pytest.mark.parametrize("audience", [["account"], "si-web", [], ["other", "account"]])
def test_wrong_audience_is_401(audience):
    assert_401(bearer(jwt_helpers.make_token(audience=audience)).get(ME))


def test_audience_among_several_is_accepted():
    assert bearer(jwt_helpers.make_token(audience=["account", "si-api"])).get(ME).status_code == 200


def test_tampered_payload_is_401():
    token = jwt_helpers.make_token(username="alice")
    header, payload, signature = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    claims["preferred_username"] = "admin"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    assert_401(bearer(f"{header}.{forged}.{signature}").get(ME))
    assert not User.objects.filter(username="admin").exists()


def test_token_signed_with_another_key_is_401():
    assert_401(bearer(jwt_helpers.make_token(key=jwt_helpers.OTHER_KEY)).get(ME))


def test_unknown_kid_is_401():
    assert_401(bearer(jwt_helpers.make_token(kid="rotated-away")).get(ME))


def test_alg_none_is_401():
    token = jwt.encode(
        {"sub": "x", "iss": "i", "aud": "si-api", "exp": int(time.time()) + 60},
        None,  # type: ignore[arg-type]
        algorithm="none",
    )
    assert_401(bearer(token).get(ME))


def test_hs256_signed_with_the_public_key_is_401():
    """Classic algorithm-confusion attack: an HS256 token whose secret is the (public) RSA key."""
    import hashlib
    import hmac

    from django.conf import settings

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    payload = {
        "sub": "attacker",
        "iss": settings.KEYCLOAK_ISSUER,
        "aud": [settings.KEYCLOAK_API_AUDIENCE],
        "exp": int(time.time()) + 300,
    }
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": jwt_helpers.KID}).encode())
    body = b64(json.dumps(payload).encode())
    secret = jwt_helpers.public_pem(jwt_helpers.SIGNING_KEY)
    sig = b64(hmac.new(secret, f"{head}.{body}".encode(), hashlib.sha256).digest())
    assert_401(bearer(f"{head}.{body}.{sig}").get(ME))
    assert not User.objects.filter(keycloak_sub="attacker").exists()


@pytest.mark.parametrize("missing", ["exp", "iss", "sub", "aud"])
def test_missing_required_claim_is_401(missing):
    assert_401(bearer(jwt_helpers.make_token(drop=(missing,))).get(ME))


def test_invalid_token_creates_no_user():
    bearer(jwt_helpers.make_token(expires_in=-300)).get(ME)
    assert User.objects.count() == 0


def test_keycloak_down_is_503_not_401(monkeypatch):
    class Down:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("connection refused")

    monkeypatch.setattr("core.accounts.authentication.get_jwks_client", lambda: Down())
    res = bearer(jwt_helpers.make_token()).get(ME)
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "service_unavailable"


# ---- valid tokens and just-in-time provisioning ------------------------------------------------------------
def test_valid_token_creates_the_user_on_first_request(auth_client):
    res = auth_client(sub="kc-sub-1", username="alice", email="alice@example.test", name="Alice A").get(ME)
    assert res.status_code == 200
    body = res.json()
    assert body["username"] == "alice" and body["email"] == "alice@example.test" and body["display_name"] == "Alice A"
    assert body["is_active"] is True and body["is_super_admin"] is False
    assert body["permissions"] == [] and body["organizations"] == []
    user = User.objects.get(keycloak_sub="kc-sub-1")
    assert str(user.pk) == body["id"] and user.id.version == 7 and user.last_login_at is not None


def test_second_request_reuses_the_same_user(auth_client):
    client = auth_client(sub="kc-sub-2")
    first = client.get(ME).json()["id"]
    assert client.get(ME).json()["id"] == first
    assert User.objects.filter(keycloak_sub="kc-sub-2").count() == 1


def test_profile_follows_keycloak_but_flags_never_come_from_the_token(auth_client):
    auth_client(sub="kc-sub-3", username="bob", email="old@example.test").get(ME)
    res = auth_client(
        sub="kc-sub-3", username="bob", email="new@example.test", claims={"is_super_admin": True, "is_active": False}
    ).get(ME)
    body = res.json()
    assert body["email"] == "new@example.test"
    assert body["is_super_admin"] is False and body["is_active"] is True


def test_deactivated_user_with_a_valid_token_is_401(auth_client, user_factory):
    user_factory(keycloak_sub="kc-sub-4", username="carol", is_active=False)
    assert_401(auth_client(sub="kc-sub-4", username="carol").get(ME))


def test_reactivated_user_can_sign_in_again(auth_client, user_factory):
    user = user_factory(keycloak_sub="kc-sub-5", username="dave", is_active=False)
    assert auth_client(sub="kc-sub-5", username="dave").get(ME).status_code == 401
    user.is_active = True
    user.save()
    assert auth_client(sub="kc-sub-5", username="dave").get(ME).status_code == 200


def test_username_used_by_another_identity_is_401(auth_client, user_factory):
    user_factory(keycloak_sub="someone-else", username="erin")
    assert_401(auth_client(sub="kc-sub-6", username="erin").get(ME))
    assert User.objects.filter(keycloak_sub="kc-sub-6").count() == 0


def test_last_login_is_refreshed_only_when_stale(auth_client):
    client = auth_client(sub="kc-sub-7")
    client.get(ME)
    first = User.objects.get(keycloak_sub="kc-sub-7").last_login_at
    assert first is not None
    client.get(ME)
    assert User.objects.get(keycloak_sub="kc-sub-7").last_login_at == first
    User.objects.filter(keycloak_sub="kc-sub-7").update(last_login_at=first - services.LAST_LOGIN_REFRESH * 2)
    client.get(ME)
    refreshed = User.objects.get(keycloak_sub="kc-sub-7").last_login_at
    assert refreshed is not None and refreshed > first - services.LAST_LOGIN_REFRESH


@pytest.mark.django_db(transaction=True)
def test_parallel_first_requests_create_one_user():
    token = jwt_helpers.make_token(sub="kc-sub-parallel", username="frank")
    workers = 8
    barrier = threading.Barrier(workers)

    def call(_: int) -> int:
        client = bearer(token)
        barrier.wait()
        try:
            return client.get(ME).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(call, range(workers)))
    assert statuses == [200] * workers
    assert User.objects.filter(keycloak_sub="kc-sub-parallel").count() == 1


# ---- the /me/ endpoint itself ---------------------------------------------------------------------------------
def test_me_rejects_writes_with_a_405_envelope(auth_client):
    res = auth_client().post(ME, {}, format="json")
    assert res.status_code == 405
    assert res.json()["error"]["code"] == "method_not_allowed"


def test_me_never_exposes_credentials_or_token(auth_client):
    body = auth_client(sub="kc-sub-8").get(ME).content.decode().lower()
    assert "password" not in body and "keycloak_sub" not in body and "token" not in body


def test_timestamps_are_utc(auth_client):
    stamp = auth_client(sub="kc-sub-utc").get(ME).json()["last_login_at"]
    assert stamp.endswith("Z") and "+" not in stamp


def test_sign_in_attempts_do_not_touch_a_deactivated_account(auth_client, user_factory):
    user = user_factory(keycloak_sub="kc-sub-9", username="erin", is_active=False, display_name="Old Name")
    res = auth_client(sub="kc-sub-9", username="erin", name="New Name").get(ME)
    assert res.status_code == 401
    user.refresh_from_db()
    assert user.display_name == "Old Name" and user.last_login_at is None
