"""Fixtures for organization-aware tests: users with memberships and clients that send the organization header.

Registered through backend/conftest.py, so every test (and the isolation harness) can use `two_orgs`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from rest_framework.test import APIClient

from core.accounts.models import User
from core.accounts.tests import jwt_helpers
from core.organizations.models import Organization

from .factories import make_member, make_org


def client_for(user: User, organization: Organization | str | None = None) -> APIClient:
    """A client signed in as `user`; `organization` becomes `X-Organization-Id` (a string is sent as is)."""
    client = APIClient(raise_request_exception=False)
    credentials = {"HTTP_AUTHORIZATION": f"Bearer {jwt_helpers.make_token(user.keycloak_sub, username=user.username)}"}
    if organization is not None:
        credentials["HTTP_X_ORGANIZATION_ID"] = str(getattr(organization, "pk", organization))
    client.credentials(**credentials)
    return client


def grant(
    user: User, organization: Organization, codes: list[str] | None, scope: str = "ORGANIZATION", **extra: Any
) -> Any:
    """Give `user` a role holding `codes` (None: every registered permission) in `organization`, bypassing the guards.
    A member of the organization is created if needed."""
    from core.organizations.models import OrganizationMembership
    from core.rbac import registry
    from core.rbac.models import Role, RoleAssignment
    from core.rbac.services import create_role

    from .factories import make_member

    if not OrganizationMembership.objects.filter(user=user, organization=organization, is_active=True).exists():
        make_member(
            user, organization, default=not OrganizationMembership.objects.filter(user=user, is_default=True).exists()
        )
    wanted = sorted(registry.codes()) if codes is None else codes
    code = f"T{len(Role.objects.for_org(organization)) + 1}"
    role = create_role(
        None, organization, {"code": code, "name_en": code, "permissions": wanted, "default_scope_type": scope, **extra}
    )
    return RoleAssignment.objects.create(organization=organization, user=user, role=role, scope_mode="INHERIT")


@dataclass
class Tenant:
    """An organization with one member (who holds every permission in it) and a client acting in it."""

    organization: Organization
    user: User
    client: APIClient


@dataclass
class TwoOrgs:
    a: Tenant
    b: Tenant
    super_admin: User
    new_user: Callable[..., User]

    def nobody(self, organization: Organization) -> APIClient:
        """A member of `organization` who holds no permission at all."""
        user = self.new_user()
        make_member(user, organization)
        return client_for(user, organization)

    def with_permissions(self, organization: Organization, codes: list[str], scope: str = "ORGANIZATION") -> APIClient:
        """A member of `organization` holding exactly `codes`."""
        user = self.new_user()
        grant(user, organization, codes, scope)
        return client_for(user, organization)

    def super_client(self, organization: Organization | None = None) -> APIClient:
        return client_for(self.super_admin, organization)


@pytest.fixture
def tenant_factory(user_factory: Callable[..., User]) -> Callable[..., Tenant]:
    def build(code: str, **user_fields: Any) -> Tenant:
        organization = make_org(code)
        user = user_factory(**user_fields)
        grant(user, organization, None)
        return Tenant(organization, user, client_for(user, organization))

    return build


@pytest.fixture
def two_orgs(tenant_factory: Callable[..., Tenant], user_factory: Callable[..., User]) -> TwoOrgs:
    """Organizations A and B, each with one member, plus a super admin who belongs to neither."""
    return TwoOrgs(
        a=tenant_factory("ORG-A", username="member_a"),
        b=tenant_factory("ORG-B", username="member_b"),
        super_admin=user_factory(username="root", is_super_admin=True),
        new_user=user_factory,
    )
