"""DRF authentication: Keycloak access tokens (RS256 JWT) validated against the realm's cached JWKS.

Checks: signature (RS256 only, so `none`/HS256 downgrade is impossible), issuer, audience `si-api`, `exp`,
`nbf` (30 s skew), required claims. Valid token -> local user (provisioned just-in-time); inactive user -> 401.
Keycloak owns identity only: no roles are read from the token (D-004).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

import jwt
from django.conf import settings
from jwt import PyJWKClient
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request

from core.audit.services import sessions
from core.common.exceptions import ServiceUnavailable

from . import services
from .models import User

logger = logging.getLogger(__name__)

ALGORITHMS = ["RS256"]


@lru_cache(maxsize=1)
def _client(url: str, lifespan: int) -> PyJWKClient:
    # PyJWKClient caches the key set for `lifespan` seconds and re-fetches when it meets an unknown `kid`.
    return PyJWKClient(url, cache_jwk_set=True, lifespan=lifespan, timeout=3)


def get_jwks_client() -> PyJWKClient:
    """Patched in tests (see core/accounts/tests/fixtures.py)."""
    return _client(settings.KEYCLOAK_JWKS_URL, settings.JWKS_CACHE_SECONDS)


def decode_token(token: str) -> dict[str, Any]:
    """Validate `token` and return its claims, or raise AuthenticationFailed / ServiceUnavailable."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in ALGORITHMS:
            raise AuthenticationFailed("Unsupported token algorithm.")
        key = get_jwks_client().get_signing_key_from_jwt(token)
        claims: dict[str, Any] = jwt.decode(
            token,
            key.key,
            algorithms=ALGORITHMS,
            audience=settings.KEYCLOAK_API_AUDIENCE,
            issuer=settings.KEYCLOAK_ISSUER,
            leeway=settings.JWT_LEEWAY_SECONDS,
            options={"require": ["exp", "iss", "sub", "aud"]},
        )
    except jwt.PyJWKClientConnectionError as exc:
        logger.error("cannot reach Keycloak JWKS", exc_info=exc)
        raise ServiceUnavailable() from exc
    except jwt.PyJWTError as exc:  # expired, wrong issuer/audience, bad signature, unknown kid, malformed...
        logger.info("token rejected: %s", type(exc).__name__)
        raise AuthenticationFailed("Invalid or expired token.") from exc
    return claims


class KeycloakJWTAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request: Request) -> tuple[User, dict[str, Any]] | None:
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != self.keyword.lower().encode():
            return None  # no credentials: the view's permission class decides (default deny -> 401)
        if len(parts) != 2:
            raise AuthenticationFailed("Invalid Authorization header.")
        try:
            token = parts[1].decode()
        except UnicodeError:
            raise AuthenticationFailed("Invalid Authorization header.") from None

        claims = decode_token(token)
        try:
            user = services.provision_user(claims)
        except services.ProvisioningError as exc:
            raise AuthenticationFailed(exc.message) from exc
        if not user.is_active:
            raise AuthenticationFailed("This account is deactivated.")
        sessions.admit(user, claims, request)  # 401 for a force-logged-out session; tracks last activity
        return user, claims

    def authenticate_header(self, request: Request) -> str:
        return f'{self.keyword} realm="{settings.KEYCLOAK_REALM}"'
