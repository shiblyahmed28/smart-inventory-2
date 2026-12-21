"""Reads for organizations. Every queryset that returns business rows starts from one organization (invariant 11)."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

from django.db.models import QuerySet

from core.accounts.models import User
from core.common.exceptions import NotFoundError

from .models import CostCentre, FiscalYear, Organization, OrganizationMembership, OrgUnit


def organizations_visible_to(user: User) -> QuerySet[Organization]:
    """Super admin: every organization. Everyone else: the active organizations of their active memberships."""
    if user.is_super_admin:
        return Organization.objects.all()
    return Organization.objects.filter(is_active=True, memberships__user=user, memberships__is_active=True).distinct()


def get_visible_organization(user: User, pk: uuid.UUID) -> Organization:
    """Out-of-reach organizations are 404, not 403: their existence is not revealed."""
    organization = organizations_visible_to(user).filter(pk=pk).first()
    if organization is None:
        raise NotFoundError()
    return organization


def active_membership(user: User, organization_id: uuid.UUID) -> OrganizationMembership | None:
    return (
        OrganizationMembership.objects.select_related("organization")
        .filter(user=user, organization_id=organization_id, is_active=True, organization__is_active=True)
        .first()
    )


def default_membership(user: User) -> OrganizationMembership | None:
    return (
        OrganizationMembership.objects.select_related("organization")
        .filter(user=user, is_default=True, is_active=True, organization__is_active=True)
        .first()
    )


def active_organization(organization_id: uuid.UUID) -> Organization | None:
    return Organization.objects.filter(pk=organization_id, is_active=True).first()


def org_units(organization: Organization) -> QuerySet[OrgUnit]:
    return OrgUnit.objects.for_org(organization).select_related("parent")


def cost_centres(organization: Organization) -> QuerySet[CostCentre]:
    return CostCentre.objects.for_org(organization).select_related("org_unit")


def fiscal_years(organization: Organization) -> QuerySet[FiscalYear]:
    return FiscalYear.objects.for_org(organization)


def memberships(organization: Organization) -> QuerySet[OrganizationMembership]:
    return OrganizationMembership.objects.filter(organization=organization).select_related("user")


def org_unit_tree(organization: Organization, *, include_inactive: bool = False) -> list[dict[str, Any]]:
    """The organization's units as nested dicts (`children`), one query. Roots are units without a parent."""
    rows = list(org_units(organization).order_by("code"))
    if not include_inactive:
        rows = [row for row in rows if row.is_active]
    nodes: dict[uuid.UUID, dict[str, Any]] = {
        row.pk: {
            "id": row.pk,
            "code": row.code,
            "name_en": row.name_en,
            "name_bn": row.name_bn,
            "type": row.type,
            "is_active": row.is_active,
            "children": [],
        }
        for row in rows
    }
    roots: list[dict[str, Any]] = []
    for row in rows:
        parent = nodes.get(row.parent_id) if row.parent_id else None
        (parent["children"] if parent else roots).append(nodes[row.pk])
    return roots


def me_organizations(user: User) -> list[dict[str, Any]]:
    """The organizations listed in `/me/` (the header switcher): memberships, or all for a super admin."""
    default_id = getattr(default_membership(user), "organization_id", None)
    return [
        {
            "id": org.pk,
            "code": org.code,
            "name_en": org.name_en,
            "name_bn": org.name_bn,
            "brand_color": org.brand_color,
            "is_default": org.pk == default_id,
        }
        for org in organizations_visible_to(user).filter(is_active=True).order_by("code")
    ]


def user_ids_with_membership_elsewhere(organization: Organization) -> QuerySet[OrganizationMembership, uuid.UUID]:
    """The users `has_membership_elsewhere` is true for, as a subquery for list filters."""
    return OrganizationMembership.objects.exclude(organization=organization).values_list("user_id", flat=True)


def has_membership_elsewhere(user: User, organization: Organization) -> bool:
    """True when the user has (or had) a membership in any organization other than this one: users are global, and an
    inactive membership can be reactivated, so it counts too."""
    return OrganizationMembership.objects.filter(user=user).exclude(organization=organization).exists()


def organization_by_id(organization_id: uuid.UUID | str) -> Organization | None:
    return Organization.objects.filter(pk=organization_id).first()


def active_organizations() -> QuerySet[Organization]:
    return Organization.objects.filter(is_active=True).order_by("code")


def active_member_ids(organization_id: uuid.UUID, user_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Those of `user_ids` who are active members of the organization."""
    if not user_ids:
        return set()
    return set(
        OrganizationMembership.objects.filter(
            organization_id=organization_id, user_id__in=user_ids, is_active=True
        ).values_list("user_id", flat=True)
    )
