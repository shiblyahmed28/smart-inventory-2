"""Reads of the warehouses app, and the two checks the posting service (5.2) asks before it writes: may stock go into
or out of this location, and does it still fit. Every read starts from the active organization (invariant 11)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from django.db.models import Count, Max, Q, QuerySet, Value
from django.db.models.functions import Length, Replace

from core.common.exceptions import UnprocessableError
from core.organizations.models import Organization
from core.rbac.scope import Scope
from core.settings_registry import selectors as settings_selectors

from .models import (
    ItemTypeWarehouseRule,
    ItemWarehousePolicy,
    Location,
    LocationLevel,
    OperationalStatus,
    Warehouse,
)

CAPACITY_SETTING = "inventory.capacity_check"
MAINTENANCE_RECEIPTS_SETTING = "warehouses.maintenance_receipts"

# The names a new organization starts with (English, Bangla). Renaming and extending them is `services.set_levels`.
DEFAULT_LEVELS = (
    ("Zone", "জোন"), ("Aisle", "আইল"), ("Rack", "র‍্যাক"), ("Shelf", "তাক"), ("Bin", "বিন"),
)  # fmt: skip


def warehouses(organization: Organization) -> QuerySet[Warehouse]:
    return (
        Warehouse.objects.for_org(organization)
        .select_related("org_unit")
        .annotate(location_count=Count("locations", filter=Q(locations__is_active=True) & Q(locations__system_type="")))
        .order_by("code")  # an annotated query ignores Meta.ordering
    )


def warehouses_in_scope(organization: Organization, scope: Scope | None) -> QuerySet[Warehouse]:
    """The warehouses a scope reaches: the ones it lists, which include those of its organization units (also a
    warehouse added to a unit later: the scope is worked out afresh after every change)."""
    found = warehouses(organization)
    if scope is None or scope.everything:
        return found
    return found.filter(pk__in=scope.warehouse_ids)


def locations(organization: Organization) -> QuerySet[Location]:
    return Location.objects.for_org(organization).select_related("warehouse", "capacity_uom")


# ---------------------------------------------------------------- levels
def level_rows(organization: Organization | uuid.UUID, warehouse_id: uuid.UUID | None = None) -> list[LocationLevel]:
    """The levels that apply: the warehouse's own set when it has one, else the organization's. When nothing was saved
    yet, the defaults as unsaved rows, so a screen can always show something to rename."""
    base = LocationLevel.objects.for_org(organization)
    if warehouse_id is not None:
        own = list(base.filter(warehouse_id=warehouse_id).order_by("depth"))
        if own:
            return own
    saved = list(base.filter(warehouse__isnull=True).order_by("depth"))
    if saved:
        return saved
    return [
        LocationLevel(organization_id=getattr(organization, "pk", organization), depth=depth, name_en=en, name_bn=bn)
        for depth, (en, bn) in enumerate(DEFAULT_LEVELS, start=1)
    ]


def deepest_location(queryset: QuerySet[Location]) -> int:
    """The greatest depth among the rows (0 when there are none)."""
    slashes = Length("path") - Length(Replace("path", Value("/"), Value("")))  # depth = slashes - 1
    return int((queryset.aggregate(deepest=Max(slashes))["deepest"] or 1) - 1)


def levels_depth_in_use(
    organization: Organization, warehouse: Warehouse | None, *, reachable: Iterable[uuid.UUID] | None = None
) -> int:
    """How deep the places go where a set of level names applies: one warehouse's own places, or, for the
    organization's set, the places of the warehouses that have no set of their own. `reachable` (a caller's warehouse
    ids; None = all) limits what is counted, so a caller hears only about the warehouses they reach. The one rule that
    `set_levels` (to refuse dropping a level in use) and the levels screen (the "in use" flag) share."""
    if warehouse is not None:
        return deepest_location(Location.objects.filter(warehouse=warehouse))
    with_own = LocationLevel.objects.for_org(organization).filter(warehouse__isnull=False).values("warehouse_id")
    used = Location.objects.for_org(organization).exclude(warehouse_id__in=with_own)
    if reachable is not None:
        used = used.filter(warehouse_id__in=list(reachable))
    return deepest_location(used)


# ---------------------------------------------------------------- the tree
def location_tree(warehouse: Warehouse, *, include_inactive: bool = False) -> list[dict[str, Any]]:
    """The warehouse's locations as nested dicts (`children`), system locations first, then by code. A deactivated
    location hides its subtree unless `include_inactive`."""
    rows = Location.objects.filter(warehouse=warehouse).select_related("capacity_uom")
    if not include_inactive:
        rows = rows.filter(is_active=True)
    levels = {row.depth: row for row in level_rows(warehouse.organization, warehouse.pk)}
    nodes: dict[uuid.UUID, dict[str, Any]] = {}
    ordered = sorted(rows, key=lambda r: (r.system_type == "", r.code))
    for row in ordered:
        level = levels.get(row.depth)
        nodes[row.pk] = {
            "id": row.pk, "code": row.code, "full_code": row.full_code, "name_en": row.name_en,
            "name_bn": row.name_bn, "parent": row.parent_id, "depth": row.depth,
            "level_name_en": None if row.system_type or level is None else level.name_en,
            "level_name_bn": None if row.system_type or level is None else level.name_bn,
            "status": row.status, "is_active": row.is_active, "system_type": row.system_type,
            "is_virtual": row.is_virtual, "is_pickable": row.is_pickable, "is_receivable": row.is_receivable,
            "capacity_qty": row.capacity_qty, "capacity_uom": row.capacity_uom_id,
            "capacity_uom_code": row.capacity_uom.code if row.capacity_uom else None,
            "capacity_weight": row.capacity_weight, "capacity_volume": row.capacity_volume, "children": [],
        }  # fmt: skip
    roots: list[dict[str, Any]] = []
    for row in ordered:
        parent = nodes.get(row.parent_id) if row.parent_id else None
        (parent["children"] if parent else roots).append(nodes[row.pk])
    return roots


# ---------------------------------------------------------------- may stock move here?
class Direction(StrEnum):
    IN = "IN"  # stock arrives (receipt, opening stock, transfer in, return)
    OUT = "OUT"  # stock leaves (issue, transfer out, disposal)


_SEVERITY = {
    OperationalStatus.ACTIVE: 0,
    OperationalStatus.MAINTENANCE: 1,
    OperationalStatus.BLOCKED: 2,
    OperationalStatus.INACTIVE: 2,
}


def _worst_status(location: Location) -> tuple[str, str]:
    """The most restrictive status among the location, its ancestors and its warehouse, with the code of the place
    that has it. A blocked rack blocks every shelf under it, a blocked warehouse every location in it."""
    chain: list[tuple[str, str]] = [(location.status, location.full_code)]
    ancestor_ids = [part for part in location.path.strip("/").split("/")[:-1] if part]
    if ancestor_ids:
        chain += list(Location.objects.filter(pk__in=ancestor_ids).values_list("status", "full_code"))
    warehouse = location.warehouse
    chain.append((warehouse.status, warehouse.code))
    return max(chain, key=lambda pair: _SEVERITY[OperationalStatus(pair[0])])


def post_block(location: Location, direction: Direction | str) -> tuple[str, str] | None:
    """`(status, where)` when stock may not move in this direction, else None. INACTIVE and BLOCKED stop everything;
    MAINTENANCE stops receipts unless the setting `warehouses.maintenance_receipts` is on (it stops nothing leaving)."""
    status, where = _worst_status(location)
    if status in (OperationalStatus.INACTIVE, OperationalStatus.BLOCKED):
        return status, where
    if status == OperationalStatus.MAINTENANCE and Direction(direction) == Direction.IN:
        allowed = settings_selectors.get(
            MAINTENANCE_RECEIPTS_SETTING, org=location.organization_id, warehouse=location.warehouse_id
        )
        if not allowed:
            return status, where
    return None


def can_post_to(location: Location, direction: Direction | str) -> bool:
    return post_block(location, direction) is None


_STATUS_WORDS = {
    OperationalStatus.INACTIVE: ("deactivated", "নিষ্ক্রিয়"),
    OperationalStatus.BLOCKED: ("blocked", "অবরুদ্ধ"),
    OperationalStatus.MAINTENANCE: ("under maintenance", "রক্ষণাবেক্ষণাধীন"),
}


def ensure_can_post_to(location: Location, direction: Direction | str) -> None:
    """Raise 422 `location_not_postable` when `can_post_to` is false. The posting service calls this for every line."""
    block = post_block(location, direction)
    if block is None:
        return
    status, where = block
    en, bn = _STATUS_WORDS[OperationalStatus(status)]
    verb_en, verb_bn = (
        ("receive stock", "মজুত গ্রহণ") if Direction(direction) == Direction.IN else ("issue stock", "মজুত প্রদান")
    )
    raise UnprocessableError(
        f"{location.full_code} cannot {verb_en}: {where} is {en}.",
        message_bn=f"{location.full_code} এ {verb_bn} করা যাবে না: {where} {bn}।",
        code="location_not_postable",
        details=[{"field": "location", "code": f"location_{status.lower()}", "message": where}],
    )


# ---------------------------------------------------------------- does it fit?
@dataclass(frozen=True)
class Usage:
    """What a location holds or is about to receive. `qty` is in the location's `capacity_uom`, `weight` in kg and
    `volume` in m³. None means unknown, and an unknown amount is not checked."""

    qty: Decimal | None = None
    weight: Decimal | None = None
    volume: Decimal | None = None


@dataclass(frozen=True)
class CapacityResult:
    mode: str  # SOFT (warn) or HARD (refuse), the setting `inventory.capacity_check`
    exceeded: tuple[str, ...]  # "qty", "weight", "volume"

    @property
    def fits(self) -> bool:
        return not self.exceeded

    @property
    def blocks(self) -> bool:
        return bool(self.exceeded) and self.mode == "HARD"


def capacity_check(location: Location, *, current: Usage, adding: Usage) -> CapacityResult:
    """Which of the location's capacities `current + adding` would exceed. A dimension with no capacity set, or with an
    unknown amount to add, is not checked. Reaching the capacity exactly is allowed."""
    mode = str(settings_selectors.get(CAPACITY_SETTING, org=location.organization_id, warehouse=location.warehouse_id))
    exceeded = []
    for name, capacity in (
        ("qty", location.capacity_qty), ("weight", location.capacity_weight), ("volume", location.capacity_volume),
    ):  # fmt: skip
        extra = getattr(adding, name)
        if capacity is None or extra is None:
            continue
        if (getattr(current, name) or Decimal(0)) + extra > capacity:
            exceeded.append(name)
    return CapacityResult(mode=mode, exceeded=tuple(exceeded))


def ensure_capacity(location: Location, *, current: Usage, adding: Usage) -> CapacityResult:
    """`capacity_check`, refusing with 422 `capacity_exceeded` when the setting is HARD. With SOFT the result comes back
    so the caller can show the warning."""
    result = capacity_check(location, current=current, adding=adding)
    if result.blocks:
        raise UnprocessableError(
            f"{location.full_code} is over its capacity ({', '.join(result.exceeded)}).",
            message_bn=f"{location.full_code} এর ধারণক্ষমতা অতিক্রম করছে ({', '.join(result.exceeded)})।",
            code="capacity_exceeded",
            details=[{"field": name, "code": "capacity_exceeded", "message": name} for name in result.exceeded],
        )
    return result


# ---------------------------------------------------------------- the warehouse team (4.2)
def team(
    organization: Organization, warehouse: Warehouse, *, include_organization_wide: bool = False
) -> list[dict[str, Any]]:
    """The people who work in a warehouse, grouped by role: whoever holds a role in force today with a scope that
    reaches it, by name, by the warehouse's organization unit, or by the role's own list. Warehouses have no in-charge
    fields (D-008): the team is read from the role assignments. Whole-organization holders are left out unless asked."""
    from core.rbac import selectors as rbac_selectors

    groups: dict[uuid.UUID, dict[str, Any]] = {}
    for assignment in rbac_selectors.assignments_reaching_warehouse(
        organization,
        warehouse.pk,
        org_unit_id=warehouse.org_unit_id,
        include_organization_wide=include_organization_wide,
    ):
        role = assignment.role
        group = groups.setdefault(
            role.pk,
            {
                "role": {"id": role.pk, "code": role.code, "name_en": role.name_en, "name_bn": role.name_bn},
                "members": [],
            },
        )
        user = assignment.user
        group["members"].append(
            {
                "user": user.pk,
                "username": user.username,
                "display_name": user.display_name or user.username,
                "assignment": assignment.pk,
                "scope_mode": assignment.scope_mode,
                "valid_from": assignment.valid_from,
                "valid_to": assignment.valid_to,
            }
        )
    return list(groups.values())


# ---------------------------------------------------------------- item-warehouse policies (4.2)
def item_policies(organization: Organization) -> QuerySet[ItemWarehousePolicy]:
    return ItemWarehousePolicy.objects.for_org(organization).select_related("item", "warehouse", "default_location")


def type_rules(organization: Organization) -> QuerySet[ItemTypeWarehouseRule]:
    return ItemTypeWarehouseRule.objects.for_org(organization).select_related("item_type", "warehouse")


class Source(StrEnum):
    POLICY = "POLICY"  # the item's own policy for this warehouse
    TYPE_RULE = "TYPE_RULE"  # the rule for the item's type
    DEFAULT = "DEFAULT"  # neither exists: allowed


@dataclass(frozen=True)
class ItemDecision:
    allowed: bool
    source: Source


def item_decision(item: Any, warehouse: Warehouse | uuid.UUID) -> ItemDecision:
    """May the warehouse hold the item, and why: the item's own policy wins, then the rule of its type, else yes. A
    deactivated item or warehouse is a different question (their own status)."""
    warehouse_id = warehouse.pk if isinstance(warehouse, Warehouse) else warehouse
    policy = ItemWarehousePolicy.objects.filter(item_id=item.pk, warehouse_id=warehouse_id).only("is_allowed").first()
    if policy is not None:
        return ItemDecision(policy.is_allowed, Source.POLICY)
    rule = (
        ItemTypeWarehouseRule.objects.filter(item_type_id=item.item_type_id, warehouse_id=warehouse_id)
        .only("is_allowed")
        .first()
    )
    if rule is not None:
        return ItemDecision(rule.is_allowed, Source.TYPE_RULE)
    return ItemDecision(True, Source.DEFAULT)


def is_item_allowed(item: Any, warehouse: Warehouse | uuid.UUID) -> bool:
    return item_decision(item, warehouse).allowed


def ensure_item_allowed(item: Any, warehouse: Warehouse | uuid.UUID) -> None:
    """For the posting service and documents that name a warehouse (FUTURE(9.x)): 422 when not allowed."""
    decision = item_decision(item, warehouse)
    if not decision.allowed:
        raise UnprocessableError(
            "This warehouse may not hold this item.",
            message_bn="এই গুদামে এই পণ্য রাখা যাবে না।",
            code="item_not_allowed",
        )


def qty_ratio(
    organization: Organization, warehouse_id: uuid.UUID, lines: Iterable[tuple[uuid.UUID, Decimal]]
) -> Decimal | None:
    """The largest share of the warehouse's limit (maximum stock, else reorder quantity) that the (item, base
    quantity) lines ask for, an item's lines added up. None when some item has neither limit."""
    asked: dict[uuid.UUID, Decimal] = {}
    for item_id, qty in lines:
        asked[item_id] = asked.get(item_id, Decimal(0)) + abs(qty)
    rows = item_policies(organization).filter(warehouse_id=warehouse_id, item_id__in=list(asked))
    limits = {x.item_id: x.max_qty or x.reorder_qty for x in rows}
    if not asked or any(not limits.get(item) for item in asked):
        return None
    return max(qty / limits[item] for item, qty in asked.items())  # type: ignore[operator]
