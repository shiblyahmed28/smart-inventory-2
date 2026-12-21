"""What an attachment can hang off. Each owner type says how to find the record inside one organization, which
organization unit it belongs to, and which permission is needed to see the record itself.

Later apps register their documents and masters from their `AppConfig.ready()`; an unregistered type is a 404.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from core.organizations.models import Organization


@dataclass(frozen=True)
class OwnerRecord:
    obj: Any
    org_unit_id: uuid.UUID | None  # None: an organization-level record, reachable only with an organization-wide scope
    warehouse_id: uuid.UUID | None = None  # set for warehouse-owned records: the warehouse scope decides instead
    own_user_ids: frozenset[uuid.UUID] = frozenset()  # people whose own record it is: no scope needed


Resolver = Callable[[Organization, uuid.UUID], OwnerRecord | None]


@dataclass(frozen=True)
class OwnerType:
    resolve: Resolver
    view_permission: str | None  # None: every member may read the record itself


_types: dict[str, OwnerType] = {}


def register(owner_type: str, resolve: Resolver, *, view_permission: str | None) -> None:
    _types[owner_type] = OwnerType(resolve=resolve, view_permission=view_permission)


def get(owner_type: str) -> OwnerType | None:
    return _types.get(owner_type)


def register_core_owners() -> None:
    from core.accounts import selectors as account_selectors
    from core.organizations import selectors as org_selectors

    def organization(org: Organization, pk: uuid.UUID) -> OwnerRecord | None:
        return OwnerRecord(org, None) if pk == org.pk else None

    def org_unit(org: Organization, pk: uuid.UUID) -> OwnerRecord | None:
        unit = org_selectors.org_units(org).filter(pk=pk).first()
        return OwnerRecord(unit, unit.pk) if unit else None

    def employee(org: Organization, pk: uuid.UUID) -> OwnerRecord | None:
        found = account_selectors.employees_of(org).filter(pk=pk).first()
        return OwnerRecord(found, found.org_unit_id) if found else None

    register("organizations.organization", organization, view_permission=None)
    register("organizations.orgunit", org_unit, view_permission=None)
    register("accounts.employee", employee, view_permission="users.employee.view")
