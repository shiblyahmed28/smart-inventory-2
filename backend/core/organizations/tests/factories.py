"""Plain factory functions for tests (no database state is kept between calls except what they create)."""

from __future__ import annotations

from typing import Any

from core.organizations.models import Organization, OrganizationMembership


def make_org(code: str = "ORG-A", **fields: Any) -> Organization:
    """The organization with this code, created on first use."""
    organization, _ = Organization.objects.get_or_create(code=code, defaults={"name_en": f"Org {code}", **fields})
    return organization


def make_member(
    user: Any, organization: Organization, *, default: bool = True, active: bool = True
) -> OrganizationMembership:
    return OrganizationMembership.objects.create(
        user=user, organization=organization, is_default=default and active, is_active=active
    )
