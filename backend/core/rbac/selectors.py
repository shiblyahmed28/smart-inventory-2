"""Reads for RBAC, including `effective_scope`, the one function that answers every access question (D-008).

Caching: the whole `permission -> scope` map of one (user, organization) is computed with three queries and kept (a) for
the rest of the request and (b) in the Django cache under `rbac:<org>:<version>:<user>:<day>`. Any change to roles,
assignments or the unit tree replaces `rbac_version:<org>`, which orphans every cached map of the organization, so a
change is visible on the very next call.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from contextvars import ContextVar
from datetime import date
from typing import Any

from django.core.cache import cache
from django.db.models import Q, QuerySet
from django.utils import timezone

from core.accounts.models import User
from core.organizations.models import Organization, OrganizationMembership, OrgUnit

from . import directory
from .models import Permission, Role, RoleAssignment, RolePermission, ScopeMode, ScopeType
from .scope import EVERYTHING, NO_ACCESS, Scope

CACHE_SECONDS = 24 * 60 * 60  # the key also holds the day: date-bounded assignments flip at midnight

# The per-request memo (reset by `RbacRequestCacheMiddleware`); None outside a request (Celery, management commands).
_request_memo: ContextVar[dict[tuple[uuid.UUID, uuid.UUID], dict[str, Scope]] | None] = ContextVar(
    "rbac_request_memo", default=None
)


def _org_id(organization: Organization | uuid.UUID) -> uuid.UUID:
    return organization.pk if isinstance(organization, Organization) else organization


# ---------------------------------------------------------------- versions
def _version_key(org_id: uuid.UUID) -> str:
    return f"rbac_version:{org_id}"


def rbac_version(organization: Organization | uuid.UUID) -> str:
    org_id = _org_id(organization)
    version = cache.get(_version_key(org_id))
    if version is None:
        version = uuid.uuid4().hex
        cache.add(_version_key(org_id), version, None)
        version = cache.get(_version_key(org_id)) or version
    return str(version)


def bump_rbac_version(organization: Organization | uuid.UUID) -> None:
    """Invalidate every cached scope of the organization (and the current request's memo)."""
    cache.set(_version_key(_org_id(organization)), uuid.uuid4().hex, None)
    memo = _request_memo.get()
    if memo is not None:
        memo.clear()


# ---------------------------------------------------------------- scope resolution
def unit_with_descendants(organization_id: uuid.UUID, unit_id: uuid.UUID) -> frozenset[uuid.UUID]:
    """The unit and all active units below it (empty when the unit itself is inactive or not in the organization)."""
    rows = list(OrgUnit.objects.filter(organization_id=organization_id, is_active=True).values_list("id", "parent_id"))
    children: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    known = set()
    for pk, parent in rows:
        children.setdefault(parent, []).append(pk)
        known.add(pk)
    if unit_id not in known:
        return frozenset()
    found, stack = set(), [unit_id]
    while stack:
        current = stack.pop()
        if current not in found:
            found.add(current)
            stack.extend(children.get(current, []))
    return frozenset(found)


def role_warehouse_ids(role: Role) -> frozenset[uuid.UUID]:
    """The role's default warehouse list (`default_scope_type` WAREHOUSES). An unsaved role has none."""
    if role._state.adding:
        return frozenset()
    return frozenset(link.warehouse_id for link in role.warehouse_links.all())


def assignment_warehouse_ids(assignment: RoleAssignment) -> frozenset[uuid.UUID]:
    """The warehouses the assignment names as reached: its list, or the ones added to its organization unit."""
    return frozenset(link.warehouse_id for link in assignment.warehouse_links.all() if not link.excluded)


def assignment_excluded_ids(assignment: RoleAssignment) -> frozenset[uuid.UUID]:
    return frozenset(link.warehouse_id for link in assignment.warehouse_links.all() if link.excluded)


def scope_of_assignment(
    organization_id: uuid.UUID,
    scope_mode: str,
    org_unit_id: uuid.UUID | None,
    role: Role,
    warehouse_ids: Collection[uuid.UUID] | None = None,
    role_warehouse_override: Collection[uuid.UUID] | None = None,
    excluded_ids: Collection[uuid.UUID] = (),
) -> Scope:
    """The scope a (mode, unit, warehouses) triple gives with this role's defaults (effective access and the can't-grant
    guard). `warehouse_ids` is the assignment's own list (mode WAREHOUSES); with INHERIT and a role whose default is
    WAREHOUSES the role's list is used (`role_warehouse_override` replaces it for a role not saved yet). With mode
    ORG_UNIT `warehouse_ids` are added to the unit's warehouses and `excluded_ids` taken out; an exclusion holds for
    this assignment only, because scopes add up."""
    if scope_mode == ScopeMode.INHERIT:
        excluded_ids = ()
        scope_mode, org_unit_id = str(role.default_scope_type), role.default_org_unit_id
        warehouse_ids = role_warehouse_override if role_warehouse_override is not None else role_warehouse_ids(role)
        if role.default_scope_type == ScopeType.ORG_UNIT:
            warehouse_ids = ()
    if scope_mode == ScopeType.ORGANIZATION:
        return EVERYTHING
    if scope_mode == ScopeType.ORG_UNIT:
        units = unit_with_descendants(organization_id, org_unit_id) if org_unit_id else frozenset()
        # Warehouses are looked up now, not stored: one added to the unit later is in reach with the next version bump.
        reached = directory.warehouses().in_units(organization_id, units) | frozenset(warehouse_ids or ())
        return Scope(granted=True, org_unit_ids=units, warehouse_ids=reached - frozenset(excluded_ids))
    if scope_mode == ScopeType.WAREHOUSES:
        return Scope(granted=True, warehouse_ids=frozenset(warehouse_ids or ()))
    return Scope(granted=True)  # NONE: the permission is held, nothing is in reach


def assignment_scope(assignment: RoleAssignment, role: Role | None = None) -> Scope:
    """What one assignment reaches today (its own list, or the role's)."""
    return scope_of_assignment(
        assignment.organization_id,
        assignment.scope_mode,
        assignment.org_unit_id,
        role or assignment.role,
        assignment_warehouse_ids(assignment),
        excluded_ids=assignment_excluded_ids(assignment),
    )


def _current_assignments(user: User, organization_id: uuid.UUID, today: date) -> QuerySet[RoleAssignment]:
    return (
        RoleAssignment.objects.filter(organization_id=organization_id, user=user, is_active=True, role__is_active=True)
        .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=today))
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
        .select_related("role")
        .prefetch_related("warehouse_links", "role__warehouse_links")
    )


def role_scopes(user: User, organization: Organization | uuid.UUID) -> list[tuple[Role, Scope]]:
    """What each of the person's current assignments reaches, with its role: for what is granted per role rather than
    by a permission code (report access). Nothing for a person who is not an active member."""
    org_id = _org_id(organization)
    member = OrganizationMembership.objects.filter(user=user, organization_id=org_id, is_active=True)
    if not user.is_active or not member.exists():
        return []
    return [(a.role, assignment_scope(a)) for a in _current_assignments(user, org_id, timezone.localdate())]


def _compute_map(user: User, organization_id: uuid.UUID, today: date) -> dict[str, Scope]:
    # A deactivated membership grants nothing, in a request or in a job (reactivating it brings the assignments back).
    if not OrganizationMembership.objects.filter(user=user, organization_id=organization_id, is_active=True).exists():
        return {}
    by_role: dict[uuid.UUID, list[Scope]] = {}
    for assignment in _current_assignments(user, organization_id, today):
        scope = assignment_scope(assignment)
        by_role.setdefault(assignment.role_id, []).append(scope)
    if not by_role:
        return {}
    result: dict[str, Scope] = {}
    pairs = RolePermission.objects.filter(role_id__in=by_role, permission__is_active=True).values_list(
        "role_id", "permission__code"
    )
    for role_id, code in pairs:
        for scope in by_role[role_id]:
            result[code] = result[code].union(scope) if code in result else scope
    return result


def permission_map(user: User, organization: Organization | uuid.UUID) -> dict[str, Scope]:
    """Every permission the user holds in the organization with its scope (union over active assignments)."""
    org_id = _org_id(organization)
    memo = _request_memo.get()
    if memo is not None and (org_id, user.pk) in memo:
        return memo[(org_id, user.pk)]
    today = timezone.localdate()
    key = f"rbac:{org_id}:{rbac_version(org_id)}:{user.pk}:{today.isoformat()}"
    cached = cache.get(key)
    if cached is not None:
        result = {code: Scope.from_dict(data) for code, data in cached.items()}
    else:
        result = _compute_map(user, org_id, today) if user.is_active else {}
        cache.set(key, {code: scope.to_dict() for code, scope in result.items()}, CACHE_SECONDS)
    if memo is not None:
        memo[(org_id, user.pk)] = result
    return result


def effective_scope(user: User, organization: Organization | uuid.UUID, permission: str) -> Scope:
    """What `permission` reaches for `user` in `organization`: the union over all their active assignments whose role
    has it. A super admin reaches everything. `granted=False` -> 403; an object outside the scope -> 404."""
    if user.is_active and user.is_super_admin:
        return EVERYTHING
    return permission_map(user, organization).get(permission, NO_ACCESS)


def has_permission(user: User, organization: Organization | uuid.UUID, permission: str) -> bool:
    return effective_scope(user, organization, permission).granted


# ---------------------------------------------------------------- lists
def permissions() -> QuerySet[Permission]:
    return Permission.objects.filter(is_active=True)


def roles(organization: Organization | uuid.UUID) -> QuerySet[Role]:
    return Role.objects.for_org(organization).select_related("default_org_unit").prefetch_related("warehouse_links")


def role_permission_codes(role: Role) -> list[str]:
    return sorted(RolePermission.objects.filter(role=role).values_list("permission__code", flat=True))


def assignments(organization: Organization | uuid.UUID) -> QuerySet[RoleAssignment]:
    return (
        RoleAssignment.objects.for_org(organization)
        .select_related("user", "role", "org_unit")
        .prefetch_related("warehouse_links")
    )


def active_assignments_of(user: User, organization: Organization | uuid.UUID) -> QuerySet[RoleAssignment]:
    return assignments(organization).filter(user=user, is_active=True)


def user_ids_with_role(
    organization: Organization | uuid.UUID, role_id: uuid.UUID
) -> QuerySet[RoleAssignment, uuid.UUID]:
    """Ids of the users who hold the role (an active assignment) in the organization."""
    return assignments(organization).filter(role_id=role_id, is_active=True).values_list("user_id", flat=True)


def user_ids_with_role_in_scope(
    organization_id: uuid.UUID,
    role_codes: Collection[str],
    *,
    org_unit_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    warehouse_assignments_only: bool = False,
) -> set[uuid.UUID]:
    """Ids of the users who hold one of the roles today with a scope that reaches the given warehouse or unit (with
    neither given: who hold one of the roles at all). Used to choose notification recipients.

    `warehouse_assignments_only` leaves out organization-wide holders: only people assigned to the warehouse itself.
    """
    today = timezone.localdate()
    held = (
        RoleAssignment.objects.filter(
            organization_id=organization_id,
            is_active=True,
            role__is_active=True,
            role__code__in=role_codes,
            user__is_active=True,
        )
        .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=today))
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
        .select_related("role")
        .prefetch_related("warehouse_links", "role__warehouse_links")
    )
    found: set[uuid.UUID] = set()
    for assignment in held:
        scope = assignment_scope(assignment)
        if warehouse_id is not None:
            reaches = warehouse_id in scope.warehouse_ids or (scope.everything and not warehouse_assignments_only)
        elif org_unit_id is not None:
            reaches = scope.includes_unit(org_unit_id)
        else:
            reaches = True
        if reaches:
            found.add(assignment.user_id)
    return found


def units_reaching_unit(organization_id: uuid.UUID, unit_id: uuid.UUID | None) -> frozenset[uuid.UUID]:
    """The unit and every unit above it whose subtree contains it: the units whose ORG_UNIT scope reaches this unit.
    The same answer as asking `unit_with_descendants` of each unit, in one query: a deactivated unit grants nothing
    below it, so the walk up stops at the first inactive one (and is empty when the unit itself is inactive)."""
    parents = dict(
        OrgUnit.objects.filter(organization_id=organization_id, is_active=True).values_list("id", "parent_id")
    )
    reaching: set[uuid.UUID] = set()
    current = unit_id
    while current is not None and current in parents and current not in reaching:
        reaching.add(current)
        current = parents[current]
    return frozenset(reaching)


def assignments_reaching_warehouse(
    organization: Organization | uuid.UUID,
    warehouse_id: uuid.UUID,
    *,
    org_unit_id: uuid.UUID | None,
    include_organization_wide: bool = False,
) -> list[RoleAssignment]:
    """The assignments in force today whose scope reaches the warehouse (the warehouse team). Organization-wide
    assignments (whole-organization admins, management) are left out unless asked for: they are not "in" the warehouse.

    `org_unit_id` is the warehouse's organization unit (None: it has none, so no unit scope reaches it). It is given
    by the caller because `core` cannot read warehouses. The answer is the one `assignment_scope` gives, worked out
    with a constant number of queries: the unit tree is read once, not once for every assignment."""
    organization_id = _org_id(organization)
    reaching_units = units_reaching_unit(organization_id, org_unit_id)
    today = timezone.localdate()
    held = (
        assignments(organization)
        .filter(is_active=True, role__is_active=True, user__is_active=True)
        .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=today))
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
        .prefetch_related("role__warehouse_links")
        .order_by("role__code", "user__username")
    )
    found = []
    for assignment in held:
        mode, unit_id, listed = assignment.scope_mode, assignment.org_unit_id, assignment_warehouse_ids(assignment)
        if mode == ScopeMode.INHERIT:  # the role's own default
            mode, unit_id, listed = (
                str(assignment.role.default_scope_type),
                assignment.role.default_org_unit_id,
                (role_warehouse_ids(assignment.role)),
            )
        if mode == ScopeType.ORGANIZATION:
            reaches = include_organization_wide
        elif mode == ScopeType.ORG_UNIT:
            own = assignment.scope_mode != ScopeMode.INHERIT  # only an assignment's own unit scope adds or excludes
            reaches = (unit_id is not None and unit_id in reaching_units) or (own and warehouse_id in listed)
            reaches = reaches and not (own and warehouse_id in assignment_excluded_ids(assignment))
        elif mode == ScopeType.WAREHOUSES:
            reaches = warehouse_id in listed
        else:  # NONE: the permission is held, nothing is in reach
            reaches = False
        if reaches:
            found.append(assignment)
    return found


def warehouse_codes(organization: Organization | uuid.UUID, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    return directory.warehouses().codes_of(_org_id(organization), ids)


def permission_payload(user: User, organization: Organization | uuid.UUID) -> list[dict[str, Any]]:
    """What the user may do in the organization, with the scope of each permission (for `/me/`, `useCan`, effective
    access screens). A super admin holds every registered permission everywhere."""
    from . import registry

    if user.is_active and user.is_super_admin:
        held = dict.fromkeys(registry.codes(), EVERYTHING)
    else:
        held = {code: scope for code, scope in permission_map(user, organization).items() if scope.granted}
    names = {p.code: p for p in Permission.objects.filter(code__in=held)}
    return [
        {
            "code": code,
            "name_en": names[code].name_en if code in names else "",
            "name_bn": names[code].name_bn if code in names else "",
            "is_sensitive": names[code].is_sensitive if code in names else False,
            "everything": scope.everything,
            "org_unit_ids": sorted(scope.org_unit_ids, key=str),
            "warehouse_ids": sorted(scope.warehouse_ids, key=str),
        }
        for code, scope in sorted(held.items())
    ]
