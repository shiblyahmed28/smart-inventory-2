"""pytest fixtures for authenticated API tests (registered through backend/conftest.py)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from core.accounts.models import User

from . import jwt_helpers


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch: pytest.MonkeyPatch) -> jwt_helpers.FakeJWKSClient:
    """No test ever calls a real Keycloak: the JWKS lookup is replaced by a local key."""
    client = jwt_helpers.FakeJWKSClient()
    monkeypatch.setattr("core.accounts.authentication.get_jwks_client", lambda: client)
    return client


@pytest.fixture
def token_factory() -> Callable[..., str]:
    return jwt_helpers.make_token


@pytest.fixture
def api_client() -> APIClient:
    return APIClient(raise_request_exception=False)


@pytest.fixture
def auth_client(api_client: APIClient) -> Callable[..., APIClient]:
    """`auth_client(sub=..., **token_overrides)` -> client sending a valid bearer token."""

    def build(**overrides: Any) -> APIClient:
        client = APIClient(raise_request_exception=False)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_helpers.make_token(**overrides)}")
        return client

    return build


@pytest.fixture
def user_factory(db: None) -> Callable[..., User]:
    """Local users for tests that need an actor without going through a request."""
    counter = iter(range(1, 10_000))

    def build(**fields: Any) -> User:
        n = next(counter)
        defaults = {"keycloak_sub": f"sub-{n}-{id(fields)}", "username": f"user{n}", "email": f"user{n}@example.test"}
        return User.objects.create(**{**defaults, **fields})

    return build


@pytest.fixture(autouse=True)
def keycloak_mock(settings: Any) -> Any:
    """Every test talks to the in-memory Keycloak admin adapter, and starts with it empty."""
    from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin

    settings.ADAPTERS = {**settings.ADAPTERS, "keycloak_admin": "mock"}
    MockKeycloakAdmin.clear()
    yield MockKeycloakAdmin
    MockKeycloakAdmin.clear()


def register_in_keycloak(user: User) -> User:
    """Give a locally created test user a matching (mock) Keycloak account, so admin calls on it succeed."""
    from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin

    MockKeycloakAdmin.accounts[user.keycloak_sub] = {
        "username": user.username, "email": user.email, "first_name": "", "last_name": "",
        "enabled": True, "temporary": False, "sessions": 2,
    }  # fmt: skip
    return user
