from __future__ import annotations

from typing import Any

from core.accounts.models import User
from core.organizations.models import Organization, OrgUnit
from core.organizations.tests.factories import make_member
from core.rbac import services
from core.rbac.models import Role, RoleAssignment

VIEW = "users.user.view"
EDIT = "users.user.edit"
ROLE_VIEW = "rbac.role.view"


def unit(org: Organization, code: str, parent: OrgUnit | None = None) -> OrgUnit:
    return OrgUnit.objects.create(organization=org, code=code, name_en=code, parent=parent)


def role(org: Organization, code: str, permissions: list[str], scope: str = "ORGANIZATION", **extra: Any) -> Role:
    return services.create_role(
        None, org, {"code": code, "name_en": code, "permissions": permissions, "default_scope_type": scope, **extra}
    )


def give(user: User, org: Organization, a_role: Role, **data: Any) -> RoleAssignment:
    """Assign directly as a super admin (the granter is not the point of the test)."""
    make_member_once(user, org)
    boss = User.objects.filter(is_super_admin=True).first() or User.objects.create(
        keycloak_sub="boss-sub", username="boss", is_super_admin=True
    )
    return services.assign_role(boss, org, {"user": user.pk, "role": a_role.pk, **data})


def make_member_once(user: User, org: Organization) -> None:
    from core.organizations.models import OrganizationMembership

    if not OrganizationMembership.objects.filter(user=user, organization=org, is_active=True).exists():
        make_member(user, org, default=not OrganizationMembership.objects.filter(user=user, is_default=True).exists())
