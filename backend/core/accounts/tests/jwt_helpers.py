"""Test helpers for Keycloak tokens: a local RSA key, a fake JWKS client and a token factory.

Every test that needs an authenticated caller uses the `token_factory` / `auth_client` fixtures
(core/accounts/tests/fixtures.py, registered in backend/conftest.py). Nothing here is a real key or secret:
the RSA keys are generated fresh on every test run.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.conf import settings

KID = "test-key-1"


def _generate() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


SIGNING_KEY = _generate()
OTHER_KEY = _generate()  # a different key to sign "forged" tokens


def private_pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def public_pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


@dataclass
class _SigningKey:
    key: Any


class FakeJWKSClient:
    """Stands in for PyJWKClient: knows one `kid`, like a realm with a single signing key."""

    def __init__(self, keys: dict[str, rsa.RSAPrivateKey] | None = None) -> None:
        self.keys = keys or {KID: SIGNING_KEY}
        self.fetches = 0

    def get_signing_key_from_jwt(self, token: str) -> _SigningKey:
        self.fetches += 1
        kid = jwt.get_unverified_header(token).get("kid")
        if kid not in self.keys:
            raise jwt.PyJWKClientError(f"Unable to find a signing key that matches: {kid!r}")
        return _SigningKey(key=self.keys[kid].public_key())


def make_token(
    sub: str | None = None,
    *,
    username: str | None = None,
    email: str | None = None,
    name: str | None = None,
    expires_in: int = 300,
    not_before_in: int | None = None,
    issuer: str | None = None,
    audience: Any = None,
    key: rsa.RSAPrivateKey | None = None,
    kid: str | None = KID,
    algorithm: str = "RS256",
    claims: dict[str, Any] | None = None,
    drop: tuple[str, ...] = (),
) -> str:
    """A Keycloak-shaped access token. Override anything to build a bad one (`drop` removes claims)."""
    sub = sub or str(uuid.uuid4())
    username = username or f"user-{sub[:8]}"
    now = int(time.time())
    payload: dict[str, Any] = {
        "iss": issuer or settings.KEYCLOAK_ISSUER,
        "aud": audience if audience is not None else [settings.KEYCLOAK_API_AUDIENCE],
        "sub": sub,
        "azp": "si-web",
        "typ": "Bearer",
        "iat": now,
        "exp": now + expires_in,
        "preferred_username": username,
        "email": email if email is not None else f"{username}@example.test",
        "name": name if name is not None else username.title(),
    }
    if not_before_in is not None:
        payload["nbf"] = now + not_before_in
    payload.update(claims or {})
    for claim in drop:
        payload.pop(claim, None)
    headers = {"kid": kid} if kid else {}
    signing = private_pem(key or SIGNING_KEY)
    return jwt.encode(payload, signing, algorithm=algorithm, headers=headers)
