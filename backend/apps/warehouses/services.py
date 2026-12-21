"""All writes of the warehouses app (4.1). Views stay thin; every write is audited in its own transaction.

Who may write: the permission must reach the warehouse, either organization-wide, through the warehouse's organization
unit (an ORG_UNIT scope), or (from 4.2) through the warehouse list. `actor=None` is the system (seeders, jobs): the
caller has already decided it may act, and the audit entry says SYSTEM.

Structure changes (create, move, bulk create, level changes) take a row lock on the warehouse first, so two of them in
the same warehouse run one after the other and a move can never close a loop. Anything that reads the level names to
check a depth then takes the organization's levels lock (shared); saving the organization's own level set takes it
exclusively. The order is always warehouse row, then place rows, then the levels lock, so nothing waits in a circle.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.masterdata import selectors as masterdata_selectors
from apps.masterdata import services as masterdata_services
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import ConflictError, NotFoundError, PermissionDeniedError, ValidationFailed
from core.organizations.models import Organization, OrgUnit
from core.rbac import selectors as rbac_selectors

from . import location_hooks, selectors, stock_presence
from .models import (
    AbcClass,
    ItemTypeWarehouseRule,
    ItemWarehousePolicy,
    Location,
    LocationLevel,
    OperationalStatus,
    SystemLocation,
    Warehouse,
    WarehouseType,
)

WAREHOUSE_CREATE = "warehouses.warehouse.create"
WAREHOUSE_EDIT = "warehouses.warehouse.edit"
MANAGE_LOCATION = "warehouses.location.manage"
MANAGE_POLICY = "warehouses.policy.manage"

WAREHOUSE_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,39}$")
LOCATION_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9._]{0,19}$")  # no '-': it separates the segments of `full_code`
MAX_LEVELS = 10
MAX_BULK = 2000

WAREHOUSE_FIELDS = (
    "code", "name_en", "name_bn", "warehouse_type", "status", "org_unit_id", "address", "latitude", "longitude",
    "is_active",
)  # fmt: skip
LOCATION_FIELDS = (
    "code", "full_code", "name_en", "name_bn", "parent_id", "status", "is_pickable", "is_receivable", "capacity_qty",
    "capacity_uom_id", "capacity_weight", "capacity_volume", "is_active",
)  # fmt: skip

# system type -> (name_en, name_bn, is_virtual, is_pickable, is_receivable)
SYSTEM_LOCATIONS = {
    SystemLocation.RECEIVING: ("Receiving", "গ্রহণ এলাকা", False, False, True),
    SystemLocation.DISPATCH: ("Dispatch", "প্রেরণ এলাকা", False, False, False),
    SystemLocation.IN_TRANSIT: ("In transit", "পথে", True, False, False),
    SystemLocation.QUARANTINE: ("Quarantine", "কোয়ারেন্টাইন", False, False, True),
}


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _scope_changed(organization_id: uuid.UUID) -> None:
    """A warehouse appeared or moved to another unit: the warehouses every ORG_UNIT scope reaches changed, so cached
    scopes are dropped now and again after commit (a concurrent request may have re-cached the old ones)."""
    rbac_selectors.bump_rbac_version(organization_id)
    transaction.on_commit(lambda: rbac_selectors.bump_rbac_version(organization_id))


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v.strip() if isinstance(v, str) else v for k, v in data.items()}


def _lock_warehouse(pk: uuid.UUID) -> Warehouse:
    """The warehouse row, locked for this transaction (only that row: not the organization it points at)."""
    return Warehouse.objects.select_for_update(of=("self",)).select_related("organization").get(pk=pk)


def lock_warehouses(ids: Iterable[uuid.UUID]) -> list[Warehouse]:
    """Lock several warehouse rows for this transaction, always in the order of their ids. A caller that holds its
    locks for a long time (an import) and needs more than one warehouse takes them all here, first, so two such callers
    can never wait for each other. Inside an open transaction only."""
    return list(Warehouse.objects.select_for_update(of=("self",)).filter(pk__in=set(ids)).order_by("pk"))


LEVELS_LOCK = 40_004  # the first key of the advisory lock on an organization's level names (the second is its id)


def _lock_levels(organization_id: uuid.UUID, *, exclusive: bool = False) -> None:
    """Hold the organization's levels lock until the end of the transaction. Shared: "I am checking a depth against
    the level names" (many at once). Exclusive: "I am changing the organization's own level set" (one at a time, and
    not while a depth is being checked)."""
    function = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {function}(%s, hashtext(%s))", [LEVELS_LOCK, str(organization_id)])


# ---------------------------------------------------------------- permission and scope
def _guard(
    actor: User | None,
    organization: Organization,
    permission: str,
    *,
    org_unit_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
) -> None:
    """The actor holds `permission` and it reaches this unit or warehouse (403 otherwise)."""
    if actor is None:
        return
    scope = rbac_selectors.effective_scope(actor, organization, permission)
    if not scope.granted:
        raise PermissionDeniedError()
    if scope.everything:
        return
    if warehouse_id is not None:  # the list of warehouses decides: a unit scope may exclude one (CR-104)
        if warehouse_id in scope.warehouse_ids:
            return
    elif org_unit_id is not None and org_unit_id in scope.org_unit_ids:
        return
    raise PermissionDeniedError(
        "This is outside the part of the organization your role covers.",
        message_bn="এটি আপনার ভূমিকার আওতার বাইরে।",
        code="scope_too_narrow",
    )


def _guard_organization(actor: User | None, organization: Organization, permission: str) -> None:
    """Organization-wide data (the default levels): the permission must be held organization-wide."""
    if actor is None:
        return
    if not rbac_selectors.effective_scope(actor, organization, permission).everything:
        raise PermissionDeniedError(
            "Changing this needs an organization-wide role.",
            message_bn="এটি পরিবর্তনের জন্য পুরো প্রতিষ্ঠানব্যাপী ভূমিকা প্রয়োজন।",
            code="scope_too_narrow",
        )


def _guard_warehouse(actor: User | None, warehouse: Warehouse, permission: str) -> None:
    _guard(actor, warehouse.organization, permission, org_unit_id=warehouse.org_unit_id, warehouse_id=warehouse.pk)


# ---------------------------------------------------------------- shared checks
def _check_name(name: str, field: str = "name_en") -> None:
    if not name.strip():
        raise _invalid(field, "Enter the English name.", "ইংরেজি নামটি দিন।", "required")


def _check_warehouse_code(code: str) -> str:
    code = code.strip().upper()
    if not WAREHOUSE_CODE_RE.match(code):
        raise _invalid(
            "code",
            "The code uses capital letters, digits, '.', '_' and '-' (up to 40 characters).",
            "কোডে বড় হাতের অক্ষর, সংখ্যা, '.', '_' ও '-' (সর্বোচ্চ চল্লিশ অক্ষর) থাকতে পারে।",
        )
    return code


def _check_location_code(code: str) -> str:
    code = code.strip().upper()
    if not LOCATION_CODE_RE.match(code):
        raise _invalid(
            "code",
            "The code uses capital letters, digits, '.' and '_' (up to 20 characters). A '-' is not allowed: it joins "
            "the parts of the full code.",
            "কোডে বড় হাতের অক্ষর, সংখ্যা, '.' ও '_' (সর্বোচ্চ ২০ অক্ষর) থাকতে পারে। '-' চলবে না: এটি পূর্ণ কোডের অংশগুলো জোড়া দেয়।",
        )
    return code


def _duplicate_code() -> ConflictError:
    return ConflictError(
        "This code is already used.", message_bn="এই কোডটি ইতিমধ্যে ব্যবহৃত হয়েছে।", code="duplicate_code"
    )


def _save_new(row: Any) -> None:
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        raise _duplicate_code() from None


def _check_status(status: Any, field: str = "status") -> str:
    if status not in OperationalStatus.values:
        raise _invalid(field, "Choose a status from the list.", "তালিকা থেকে একটি অবস্থা বেছে নিন।")
    return str(status)


def _unit(organization: Organization, unit_id: uuid.UUID | None) -> OrgUnit | None:
    if unit_id is None:
        return None
    unit = OrgUnit.objects.for_org(organization).filter(pk=unit_id).first()
    if unit is None:
        raise _invalid("org_unit", "Organization unit not found.", "সাংগঠনিক ইউনিট পাওয়া যায়নি।", "not_found")
    if not unit.is_active:
        raise _invalid(
            "org_unit",
            "This organization unit is deactivated and cannot be used.",
            "এই সাংগঠনিক ইউনিটটি নিষ্ক্রিয়, ব্যবহার করা যাবে না।",
            "inactive",
        )
    return unit


def _check_geo(data: dict[str, Any]) -> None:
    for field, limit in (("latitude", 90), ("longitude", 180)):
        value = data.get(field)
        if value is not None and abs(Decimal(value)) > limit:
            raise _invalid(
                field,
                f"The {field} must be between -{limit} and {limit}.",
                f"{field} -{limit} থেকে {limit} এর মধ্যে হতে হবে।",
                "out_of_range",
            )


def _set_status(row: Warehouse | Location, status: str, actor: User | None) -> None:
    """Move a row to `status`, keeping `is_active` and the deactivation columns in step (the database checks it)."""
    row.status = status
    if status == OperationalStatus.INACTIVE:
        row.is_active = False
        row.deactivated_at = timezone.now()
        row.deactivated_by = actor
    else:
        row.is_active = True
        row.deactivated_at = None
        row.deactivated_by = None
    row.updated_by = actor
    row.save()


def _audit_action(prefix: str, before: str, after: str) -> str:
    if after == OperationalStatus.INACTIVE:
        return f"{prefix}.deactivated"
    if before == OperationalStatus.INACTIVE:
        return f"{prefix}.reactivated"
    return f"{prefix}.status_changed"


# ---------------------------------------------------------------- levels
def ensure_default_levels(organization: Organization) -> None:
    """Zone > Aisle > Rack > Shelf > Bin for an organization that has no default levels yet. Safe to call at any time,
    also from two requests at once."""
    if LocationLevel.objects.for_org(organization).filter(warehouse__isnull=True).exists():
        return
    with transaction.atomic():
        # The first levels are made under the same lock as saving the set, so a save that shortens them cannot
        # interleave with this insert (the insert would bring back the depths the save deleted).
        _lock_levels(organization.pk, exclusive=True)
        _make_default_levels(organization)


def _make_default_levels(organization: Organization) -> None:
    if LocationLevel.objects.for_org(organization).filter(warehouse__isnull=True).exists():
        return
    LocationLevel.objects.bulk_create(
        [
            LocationLevel(organization=organization, depth=depth, name_en=en, name_bn=bn)
            for depth, (en, bn) in enumerate(selectors.DEFAULT_LEVELS, start=1)
        ],
        ignore_conflicts=True,
    )


def _level_names(rows: list[LocationLevel]) -> list[dict[str, str]]:
    return [{"name_en": r.name_en, "name_bn": r.name_bn} for r in rows]


@transaction.atomic
def set_levels(
    actor: User | None, organization: Organization, warehouse: Warehouse | None, levels: list[dict[str, Any]]
) -> list[LocationLevel]:
    """Replace the level names of the organization (`warehouse` None) or of one warehouse, in order from the top.

    Depth follows the list: one entry is one level. Names can change at any time; a level that locations use cannot be
    dropped (409 `level_in_use`). For a warehouse an empty list removes its own set, so it follows the organization's
    again. Level rows are configuration, not history, so a removed level is deleted (the audit entry keeps its name)."""
    if warehouse is None:
        _guard_organization(actor, organization, MANAGE_LOCATION)
        _lock_levels(organization.pk, exclusive=True)  # two saves of the set, or a save and a create, run in turn
        ensure_default_levels(organization)
    else:
        warehouse = _lock_warehouse(warehouse.pk)
        _guard_warehouse(actor, warehouse, MANAGE_LOCATION)
        _lock_levels(organization.pk)  # an empty list falls back to the organization's set, which must not change now
    if len(levels) > MAX_LEVELS or (warehouse is None and not levels):
        raise _invalid(
            "levels",
            f"Give between 1 and {MAX_LEVELS} levels.",
            f"১ থেকে {MAX_LEVELS}টি স্তর দিন।",
            "out_of_range",
        )
    cleaned = []
    for number, level in enumerate(levels, start=1):
        level = _clean(level)
        if not level.get("name_en"):
            raise _invalid(f"levels.{number}.name_en", "Enter the English name.", "ইংরেজি নামটি দিন।", "required")
        cleaned.append({"name_en": level["name_en"], "name_bn": level.get("name_bn", "")})

    base = LocationLevel.objects.for_org(organization)
    own = base.filter(warehouse=warehouse)
    before = _level_names(list(own.order_by("depth")))
    # How deep do locations already go, where these levels apply?
    in_use = selectors.levels_depth_in_use(organization, warehouse)
    # With no list of its own a warehouse follows the organization's levels, so those must be deep enough.
    remaining = len(cleaned) or len(selectors.level_rows(organization))
    if remaining < in_use:
        raise ConflictError(
            f"Locations already use {in_use} levels.",
            message_bn=f"অবস্থানগুলো ইতিমধ্যে {in_use}টি স্তর ব্যবহার করছে।",
            code="level_in_use",
        )
    existing = {row.depth: row for row in own}
    for depth, level in enumerate(cleaned, start=1):
        row = existing.get(depth)
        if row is None:
            try:
                with transaction.atomic():
                    LocationLevel.objects.create(
                        organization=organization, warehouse=warehouse, depth=depth, created_by=actor,
                        updated_by=actor, **level,
                    )  # fmt: skip
            except IntegrityError:  # the locks make this unreachable; if it ever happens it is a conflict, not a 500
                raise ConflictError(
                    "The level names were changed by someone else. Reload and try again.",
                    message_bn="স্তরের নাম অন্য কেউ পরিবর্তন করেছেন। আবার লোড করে চেষ্টা করুন।",
                    code="levels_changed",
                ) from None
        elif (row.name_en, row.name_bn) != (level["name_en"], level["name_bn"]):
            row.name_en, row.name_bn, row.updated_by = level["name_en"], level["name_bn"], actor
            row.save()
    own.filter(depth__gt=len(cleaned)).delete()
    result = list(own.order_by("depth"))
    audit.record(
        actor,
        "warehouses.levels.changed",
        warehouse or organization,
        {"before": before, "after": _level_names(result)},
        organization=organization,
        org_unit_id=warehouse.org_unit_id if warehouse else None,
    )
    return result


# ---------------------------------------------------------------- warehouses
WAREHOUSE_ENTITY = "WAREHOUSE"  # the custom field entity of a warehouse (masterdata.CustomEntity.WAREHOUSE)


def _warehouse_snapshot(warehouse: Warehouse, custom: dict[str, Any] | None = None) -> dict[str, Any]:
    """The audited state: the fields, and the custom field values by code once there are any."""
    state = audit.snapshot(warehouse, WAREHOUSE_FIELDS)
    return {**state, "custom_fields": custom} if custom else state


@transaction.atomic
def create_warehouse(actor: User | None, organization: Organization, data: dict[str, Any]) -> Warehouse:
    """A warehouse with its four system locations. The first one also creates the organization's default levels.
    `custom_fields` are the values of the organization's active warehouse fields (`{code: value}`)."""
    supplied = data.get("custom_fields") or {}
    data = _clean({k: v for k, v in data.items() if k != "custom_fields"})
    _check_name(data.get("name_en", ""))
    unit = _unit(organization, data.get("org_unit"))
    try:
        _guard(actor, organization, WAREHOUSE_CREATE, org_unit_id=unit.pk if unit else None)
    except PermissionDeniedError as exc:
        if exc.code != "scope_too_narrow":
            raise
        if unit is None:  # no unit was sent: this role reaches only some units, so one must be chosen
            raise _invalid(
                "org_unit",
                "Choose an organization unit: your role covers only some units.",
                "একটি সাংগঠনিক ইউনিট বেছে নিন: আপনার ভূমিকা শুধু কিছু ইউনিটের জন্য।",
                "required",
            ) from None
        raise _invalid(
            "org_unit", "Organization unit not found.", "সাংগঠনিক ইউনিট পাওয়া যায়নি।", "not_found"
        ) from None
    kind = data.get("warehouse_type", WarehouseType.CENTRAL)
    if kind not in WarehouseType.values:
        raise _invalid("warehouse_type", "Choose a type from the list.", "তালিকা থেকে একটি ধরন বেছে নিন।")
    _check_geo(data)
    warehouse = Warehouse(
        organization=organization, code=_check_warehouse_code(data.get("code", "")), name_en=data["name_en"],
        name_bn=data.get("name_bn", ""), warehouse_type=kind, org_unit=unit, address=data.get("address", ""),
        latitude=data.get("latitude"), longitude=data.get("longitude"), created_by=actor, updated_by=actor,
    )  # fmt: skip
    _save_new(warehouse)
    ensure_default_levels(organization)
    ensure_system_locations(actor, warehouse)
    _scope_changed(organization.pk)
    _, custom = masterdata_services.apply_custom_values(organization, warehouse, supplied, WAREHOUSE_ENTITY)
    audit.record(
        actor, "warehouses.warehouse.created", warehouse, audit.diff({}, _warehouse_snapshot(warehouse, custom)),
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return warehouse


@transaction.atomic
def update_warehouse(actor: User | None, warehouse: Warehouse, data: dict[str, Any]) -> Warehouse:
    """Everything but the code. A change of `status` goes through `set_warehouse_status`. Moving the warehouse to
    another organization unit needs the permission for both units."""
    organization = warehouse.organization
    warehouse = _lock_warehouse(warehouse.pk)
    _guard_warehouse(actor, warehouse, WAREHOUSE_EDIT)
    supplied = data.get("custom_fields") or {}
    data = _clean({k: v for k, v in data.items() if k != "custom_fields"})
    before_custom = masterdata_selectors.custom_values_for([warehouse], WAREHOUSE_ENTITY)[warehouse.pk]
    before = _warehouse_snapshot(warehouse, before_custom)
    if "org_unit" in data:
        unit = _unit(organization, data["org_unit"])
        if unit is not None and unit.pk != warehouse.org_unit_id:
            try:
                _guard(actor, organization, WAREHOUSE_EDIT, org_unit_id=unit.pk)
            except PermissionDeniedError:
                raise _invalid(
                    "org_unit", "Organization unit not found.", "সাংগঠনিক ইউনিট পাওয়া যায়নি।", "not_found"
                ) from None
        elif unit is None and warehouse.org_unit_id is not None:
            _guard_organization(
                actor, organization, WAREHOUSE_EDIT
            )  # no unit = visible to organization-wide roles only
        if unit != warehouse.org_unit:
            _scope_changed(organization.pk)
        warehouse.org_unit = unit
    if "warehouse_type" in data:
        if data["warehouse_type"] not in WarehouseType.values:
            raise _invalid("warehouse_type", "Choose a type from the list.", "তালিকা থেকে একটি ধরন বেছে নিন।")
        warehouse.warehouse_type = data["warehouse_type"]
    _check_geo(data)
    for name in ("name_en", "name_bn", "address", "latitude", "longitude"):
        if name in data:
            setattr(warehouse, name, data[name])
    _check_name(warehouse.name_en)
    warehouse.updated_by = actor
    status_action: tuple[str, str, str] | None = None
    if "status" in data and data["status"] != warehouse.status:
        new_status = _check_status(data["status"])
        status_action = (
            _audit_action("warehouses.warehouse", warehouse.status, new_status),
            warehouse.status,
            new_status,
        )
        warehouse.save()
        _apply_warehouse_status(actor, warehouse, new_status)
    else:
        warehouse.save()
    _, after_custom = masterdata_services.apply_custom_values(
        organization, warehouse, supplied, WAREHOUSE_ENTITY
    )  # an empty `supplied` changes nothing but still checks that every required field has a value
    if status_action:  # also under the name the status actions use, so a search by action finds a PATCH too
        audit.record(
            actor, status_action[0], warehouse, audit.diff({"status": status_action[1]}, {"status": status_action[2]}),
            org_unit_id=warehouse.org_unit_id,
        )  # fmt: skip
    audit.record(
        actor, "warehouses.warehouse.updated", warehouse,
        audit.diff(before, _warehouse_snapshot(warehouse, after_custom)),
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return warehouse


def _apply_warehouse_status(actor: User | None, warehouse: Warehouse, status: str) -> None:
    if status == OperationalStatus.INACTIVE and stock_presence.presence().warehouse_holds_stock(
        warehouse.organization_id, warehouse.pk
    ):
        raise ConflictError(
            "The warehouse still holds stock. Move it out or write it off first.",
            message_bn="গুদামে এখনো মজুত আছে। আগে তা সরান বা অবলোপন করুন।",
            code="has_stock",
        )
    _set_status(warehouse, status, actor)


@transaction.atomic
def set_warehouse_status(actor: User | None, warehouse: Warehouse, status: str) -> Warehouse:
    """ACTIVE, MAINTENANCE, BLOCKED or INACTIVE. INACTIVE is the deactivation (the row stays, nothing posts to it)."""
    warehouse = _lock_warehouse(warehouse.pk)
    _guard_warehouse(actor, warehouse, WAREHOUSE_EDIT)
    status = _check_status(status)
    before = _warehouse_snapshot(warehouse)
    old = warehouse.status
    if status != old:
        _apply_warehouse_status(actor, warehouse, status)
        audit.record(
            actor, _audit_action("warehouses.warehouse", old, status), warehouse,
            audit.diff(before, _warehouse_snapshot(warehouse)), org_unit_id=warehouse.org_unit_id,
        )  # fmt: skip
    return warehouse


def set_warehouse_active(actor: User | None, warehouse: Warehouse, active: bool) -> Warehouse:
    return set_warehouse_status(actor, warehouse, OperationalStatus.ACTIVE if active else OperationalStatus.INACTIVE)


# ---------------------------------------------------------------- locations
def _location_snapshot(location: Location) -> dict[str, Any]:
    return audit.snapshot(location, LOCATION_FIELDS)


def _capacity(organization: Organization, data: dict[str, Any], current: Location | None = None) -> dict[str, Any]:
    """The capacity columns named in `data`, checked. Quantity needs its unit of measure."""
    out: dict[str, Any] = {}
    for name in ("capacity_qty", "capacity_weight", "capacity_volume"):
        if name in data:
            value = data[name]
            if value is not None and Decimal(value) < 0:
                raise _invalid(name, "The capacity cannot be negative.", "ধারণক্ষমতা ঋণাত্মক হতে পারে না।", "negative")
            out[name] = value
    if "capacity_uom" in data:
        unit = None
        if data["capacity_uom"] is not None:
            unit = masterdata_selectors.uoms(organization).filter(pk=data["capacity_uom"], is_active=True).first()
            if unit is None:
                raise _invalid("capacity_uom", "Unit of measure not found.", "পরিমাপের একক পাওয়া যায়নি।", "not_found")
        out["capacity_uom"] = unit
    qty = out.get("capacity_qty", current.capacity_qty if current else None)
    unit_after = out.get("capacity_uom", current.capacity_uom if current else None)
    if qty is not None and unit_after is None:
        raise _invalid(
            "capacity_uom",
            "Choose the unit of measure of the quantity capacity.",
            "পরিমাণ ধারণক্ষমতার পরিমাপের একক বেছে নিন।",
            "required",
        )
    return out


def ensure_system_locations(actor: User | None, warehouse: Warehouse) -> list[Location]:
    """Receiving, Dispatch, In transit and Quarantine of the warehouse; a missing one is made. Returns all four."""
    have = {row.system_type: row for row in Location.objects.filter(warehouse=warehouse).exclude(system_type="")}
    made = []
    for kind, (name_en, name_bn, virtual, pickable, receivable) in SYSTEM_LOCATIONS.items():
        if kind in have:
            continue
        row = Location(
            organization=warehouse.organization, warehouse=warehouse, code=kind.value, full_code=kind.value,
            name_en=name_en, name_bn=name_bn, system_type=kind, is_virtual=virtual, is_pickable=pickable,
            is_receivable=receivable, created_by=actor, updated_by=actor,
        )  # fmt: skip
        made.append(row)
    for row in made:
        _save_new(row)
        row.path = f"/{row.pk}/"
        Location.objects.filter(pk=row.pk).update(path=row.path)
        have[row.system_type] = row
    location_hooks.created(actor, made)
    return [have[kind] for kind in SYSTEM_LOCATIONS]


def _parent(warehouse: Warehouse, parent_id: uuid.UUID | None, *, lock: bool = False) -> Location | None:
    if parent_id is None:
        return None
    found = Location.objects.filter(pk=parent_id, warehouse=warehouse)
    parent = (found.select_for_update() if lock else found).first()
    if parent is None:
        raise _invalid("parent", "Location not found.", "অবস্থান পাওয়া যায়নি।", "not_found")
    if parent.system_type:
        raise _invalid(
            "parent",
            "A system location cannot have locations under it.",
            "সিস্টেম অবস্থানের অধীনে অন্য অবস্থান রাখা যায় না।",
            "system_location",
        )
    if not parent.is_active:
        raise _invalid(
            "parent",
            "This location is deactivated and cannot hold new ones.",
            "এই অবস্থানটি নিষ্ক্রিয়, এতে নতুন অবস্থান রাখা যাবে না।",
            "inactive",
        )
    return parent


def _check_depth(warehouse: Warehouse, depth: int, field: str = "parent") -> None:
    _lock_levels(warehouse.organization_id)  # the level names cannot change between this check and the write
    available = len(selectors.level_rows(warehouse.organization, warehouse.pk))
    if depth > available:
        raise _invalid(
            field,
            f"The location tree of this warehouse has {available} levels. Add a level first.",
            f"এই গুদামের অবস্থান ট্রিতে {available}টি স্তর আছে। আগে একটি স্তর যোগ করুন।",
            "too_deep",
        )


def _check_warehouse_open(warehouse: Warehouse) -> None:
    if warehouse.status == OperationalStatus.INACTIVE:
        raise ConflictError(
            "This warehouse is deactivated. Reactivate it first.",
            message_bn="এই গুদামটি নিষ্ক্রিয়। আগে সক্রিয় করুন।",
            code="warehouse_inactive",
        )


@transaction.atomic
def create_location(actor: User | None, warehouse: Warehouse, data: dict[str, Any]) -> Location:
    warehouse = _lock_warehouse(warehouse.pk)  # first, like move and bulk: a move cannot slip past a new child
    _guard_warehouse(actor, warehouse, MANAGE_LOCATION)
    _check_warehouse_open(warehouse)
    data = _clean(data)
    code = _check_location_code(data.get("code", ""))
    parent = _parent(warehouse, data.get("parent"), lock=True)
    depth = (parent.depth if parent else 0) + 1
    _check_depth(warehouse, depth)
    capacity = _capacity(warehouse.organization, data)
    location = Location(
        organization=warehouse.organization, warehouse=warehouse, parent=parent, code=code,
        full_code=f"{parent.full_code}-{code}" if parent else code, name_en=data.get("name_en") or code,
        name_bn=data.get("name_bn", ""), is_pickable=data.get("is_pickable", True),
        is_receivable=data.get("is_receivable", True), created_by=actor, updated_by=actor, **capacity,
    )  # fmt: skip
    _save_new(location)
    location.path = f"{parent.path if parent else '/'}{location.pk}/"
    Location.objects.filter(pk=location.pk).update(path=location.path)
    location_hooks.created(actor, [location])
    audit.record(
        actor, "warehouses.location.created", location, audit.diff({}, _location_snapshot(location)),
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return location


def _locked(location: Location) -> Location:
    return (
        Location.objects.select_for_update(of=("self",)).select_related("warehouse__organization").get(pk=location.pk)
    )


@transaction.atomic
def update_location(actor: User | None, location: Location, data: dict[str, Any]) -> Location:
    """Names, flags, capacity and status. The code and the place in the tree change only by `move_location` (the code
    never: it is on printed labels)."""
    location = _locked(location)
    warehouse = location.warehouse
    _guard_warehouse(actor, warehouse, MANAGE_LOCATION)
    data = _clean(data)
    before = _location_snapshot(location)
    for name in ("name_en", "name_bn", "is_pickable", "is_receivable"):
        if name in data:
            setattr(location, name, data[name])
    _check_name(location.name_en)
    for name, value in _capacity(warehouse.organization, data, location).items():
        setattr(location, name, value)
    location.updated_by = actor
    location.save()
    if "status" in data and data["status"] != location.status:
        old_status, new_status = location.status, _check_status(data["status"])
        _change_location_status(actor, location, new_status)
        audit.record(  # also under the name the status actions use, so a search by action finds a PATCH too
            actor, _audit_action("warehouses.location", old_status, new_status), location,
            audit.diff({"status": old_status}, {"status": new_status}), org_unit_id=warehouse.org_unit_id,
        )  # fmt: skip
    audit.record(
        actor, "warehouses.location.updated", location, audit.diff(before, _location_snapshot(location)),
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return location


def _lock_active_parent(parent_id: uuid.UUID) -> bool:
    """Lock the parent row and say whether it is active."""
    return Location.objects.select_for_update().filter(pk=parent_id, is_active=True).first() is not None


def _change_location_status(actor: User | None, location: Location, status: str) -> None:
    old = location.status
    if status == OperationalStatus.INACTIVE:
        if location.system_type:
            raise ConflictError(
                "A system location cannot be deactivated.",
                message_bn="সিস্টেম অবস্থান নিষ্ক্রিয় করা যায় না।",
                code="system_location",
            )
        if Location.objects.filter(parent=location, is_active=True).exists():
            raise ConflictError(
                "Deactivate or move the locations under it first.",
                message_bn="আগে এর অধীনের অবস্থানগুলো নিষ্ক্রিয় করুন বা সরান।",
                code="has_active_children",
            )
        if stock_presence.presence().location_holds_stock(location.organization_id, location.pk):
            raise ConflictError(
                "The location still holds stock. Move it out or write it off first.",
                message_bn="অবস্থানে এখনো মজুত আছে। আগে তা সরান বা অবলোপন করুন।",
                code="has_stock",
            )
    elif old == OperationalStatus.INACTIVE:
        _check_warehouse_open(location.warehouse)
        # the parent row is locked, so it cannot be deactivated between this check and the write
        if location.parent_id and not _lock_active_parent(location.parent_id):
            raise ConflictError(
                "Reactivate the location above it first.",
                message_bn="আগে এর উপরের অবস্থানটি সক্রিয় করুন।",
                code="parent_inactive",
            )
    _set_status(location, status, actor)


@transaction.atomic
def set_location_status(actor: User | None, location: Location, status: str) -> Location:
    location = _locked(location)
    _guard_warehouse(actor, location.warehouse, MANAGE_LOCATION)
    status = _check_status(status)
    if status != location.status:
        before, old = _location_snapshot(location), location.status
        _change_location_status(actor, location, status)
        audit.record(
            actor, _audit_action("warehouses.location", old, status), location,
            audit.diff(before, _location_snapshot(location)), org_unit_id=location.warehouse.org_unit_id,
        )  # fmt: skip
    return location


def set_location_active(actor: User | None, location: Location, active: bool) -> Location:
    return set_location_status(actor, location, OperationalStatus.ACTIVE if active else OperationalStatus.INACTIVE)


@transaction.atomic
def move_location(actor: User | None, location: Location, parent_id: uuid.UUID | None) -> Location:
    """Put a location (and everything under it) below another one of the same warehouse, or at the top (`None`).
    Refused: under itself or one of its own descendants (400 `cycle`), a system location, a depth the levels do not
    reach, and a `full_code` that already exists."""
    warehouse = _lock_warehouse(location.warehouse_id)
    _guard_warehouse(actor, warehouse, MANAGE_LOCATION)
    _check_warehouse_open(warehouse)
    location = Location.objects.select_for_update().get(pk=location.pk)
    if location.system_type:
        raise ConflictError(
            "A system location cannot be moved.", message_bn="সিস্টেম অবস্থান সরানো যায় না।", code="system_location"
        )
    parent = _parent(warehouse, parent_id, lock=True)  # so the parent cannot be deactivated under the move
    if parent is not None and (parent.pk == location.pk or parent.path.startswith(location.path)):
        raise _invalid(
            "parent",
            "A location cannot be moved under itself or one of its own sub-locations.",
            "একটি অবস্থান নিজের বা নিজের উপ-অবস্থানের অধীনে সরানো যায় না।",
            "cycle",
        )
    subtree = list(Location.objects.select_for_update().filter(warehouse=warehouse, path__startswith=location.path))
    height = max(row.depth for row in subtree) - location.depth
    _check_depth(warehouse, (parent.depth if parent else 0) + 1 + height)
    before = _location_snapshot(location) | {"path": location.path}
    old_path, old_code = location.path, location.full_code
    new_path = f"{parent.path if parent else '/'}{location.pk}/"
    new_code = f"{parent.full_code}-{location.code}" if parent else location.code
    renamed = {row.pk: new_code + row.full_code[len(old_code) :] for row in subtree}
    clash = (
        Location.objects.filter(warehouse=warehouse, full_code__in=renamed.values())
        .exclude(pk__in=[row.pk for row in subtree])
        .exists()
    )
    if clash:
        raise _duplicate_code()
    for row in subtree:
        row.path = new_path + row.path[len(old_path) :]
        row.full_code = renamed[row.pk]
        row.updated_by = actor
    location = next(row for row in subtree if row.pk == location.pk)
    location.parent = parent
    try:
        with transaction.atomic():
            Location.objects.bulk_update(subtree, ["path", "full_code", "updated_by"])
            location.save(update_fields=["parent"])
    except IntegrityError:
        raise _duplicate_code() from None
    audit.record(
        actor, "warehouses.location.moved", location,
        audit.diff(before, _location_snapshot(location) | {"path": location.path}), org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return location


# ---------------------------------------------------------------- bulk creation
@dataclass
class BulkResult:
    created: list[Location]
    existing: int  # codes that were already there and left alone (`skip_existing`)
    full_codes: list[str]  # every full code the request names, in creation order (the preview)


def _segments(spec: dict[str, Any], number: int) -> list[str]:
    """The codes one `levels` entry stands for: `{"prefix": "R", "start": 1, "end": 10, "width": 2}` is R01..R10, and
    `{"codes": ["A", "B"]}` is those two."""
    field = f"levels.{number}"
    if spec.get("codes") is not None:
        codes = [_check_location_code(str(c)) for c in spec["codes"]]
    else:
        start, end, width = spec.get("start"), spec.get("end"), int(spec.get("width") or 0)
        if not isinstance(start, int) or not isinstance(end, int) or isinstance(start, bool) or isinstance(end, bool):
            raise _invalid(
                field, "Give a start and an end number, or a list of codes.", "শুরু ও শেষ সংখ্যা অথবা কোডের তালিকা দিন।",
                "required",
            )  # fmt: skip
        if end < start or end - start + 1 > MAX_BULK:
            raise _invalid(
                field, f"The range must have 1 to {MAX_BULK} numbers.", f"পরিসরে ১ থেকে {MAX_BULK}টি সংখ্যা থাকতে হবে।",
                "out_of_range",
            )  # fmt: skip
        prefix = str(spec.get("prefix", ""))
        codes = [_check_location_code(f"{prefix}{n:0{width}d}") for n in range(start, end + 1)]
    if not codes:
        raise _invalid(field, "Give at least one code.", "কমপক্ষে একটি কোড দিন।", "required")
    if len(set(codes)) != len(codes):
        raise _invalid(field, "A code is listed twice.", "একটি কোড দুইবার দেওয়া হয়েছে।", "duplicate")
    return codes


@transaction.atomic
def bulk_create_locations(
    actor: User | None,
    warehouse: Warehouse,
    *,
    parent_id: uuid.UUID | None,
    levels: list[dict[str, Any]],
    skip_existing: bool = False,
    preview: bool = False,
) -> BulkResult:
    """Make a whole branch in one call: `levels` is one entry per depth, and every code of an entry is made under every
    location of the entry above, so Rack R1-R10 then Shelf S1-S5 under `parent` gives 10 racks with 5 shelves each (60
    rows). All or nothing, at most `MAX_BULK` rows, one audit entry. A code that already exists is a 409, unless
    `skip_existing`, which leaves it as it is and builds below it. `preview` returns the codes without writing."""
    warehouse = _lock_warehouse(warehouse.pk)
    _guard_warehouse(actor, warehouse, MANAGE_LOCATION)
    _check_warehouse_open(warehouse)
    if not levels:
        raise _invalid("levels", "Give at least one level to create.", "তৈরির জন্য কমপক্ষে একটি স্তর দিন।", "required")
    parent = _parent(warehouse, parent_id, lock=True)
    _check_depth(warehouse, (parent.depth if parent else 0) + len(levels), "levels")
    codes_by_level = [_segments(_clean(spec), number) for number, spec in enumerate(levels)]

    # The full codes of every level, and the total, before anything is written.
    total, width = 0, 1
    for codes in codes_by_level:
        width *= len(codes)
        total += width
        if total > MAX_BULK:
            raise _invalid(
                "levels", f"At most {MAX_BULK} locations can be created in one call.",
                f"একবারে সর্বোচ্চ {MAX_BULK}টি অবস্থান তৈরি করা যায়।", "too_many",
            )  # fmt: skip
    base = parent.full_code if parent else ""
    planned: list[list[str]] = []  # per level, the full codes
    previous = [base]
    for codes in codes_by_level:
        previous = [f"{p}-{c}" if p else c for p in previous for c in codes]
        planned.append(previous)
    every = [code for level in planned for code in level]
    found = {row.full_code: row for row in Location.objects.filter(warehouse=warehouse, full_code__in=every)}
    if found and not skip_existing:
        raise ConflictError(
            f"{len(found)} of these codes already exist, for example {sorted(found)[0]}.",
            message_bn=f"এই কোডগুলোর {len(found)}টি আগে থেকেই আছে, যেমন {sorted(found)[0]}।",
            code="duplicate_code",
        )
    if preview:
        return BulkResult(created=[], existing=len(found), full_codes=every)

    created: list[Location] = []
    parents: list[Location | None] = [parent]
    for level_codes in codes_by_level:
        next_parents: list[Location | None] = []
        fresh: list[Location] = []
        for above in parents:
            for code in level_codes:
                full = f"{above.full_code}-{code}" if above else code
                row = found.get(full)
                if row is None:
                    row = Location(
                        organization=warehouse.organization, warehouse=warehouse, parent=above, code=code,
                        full_code=full, name_en=code, created_by=actor, updated_by=actor,
                    )  # fmt: skip
                    fresh.append(row)
                next_parents.append(row)
        try:
            with transaction.atomic():
                Location.objects.bulk_create(fresh)
        except IntegrityError:
            raise _duplicate_code() from None
        for row in fresh:
            row.path = f"{row.parent.path if row.parent else '/'}{row.pk}/"
        Location.objects.bulk_update(fresh, ["path"])
        created += fresh
        parents = next_parents
    location_hooks.created(actor, created)
    audit.record(
        actor, "warehouses.location.bulk_created", warehouse,
        {"parent": parent.full_code if parent else None, "created": len(created), "existing": len(found),
         "levels": levels, "first": created[0].full_code if created else None,
         "last": created[-1].full_code if created else None},
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return BulkResult(created=created, existing=len(found), full_codes=every)


def get_warehouse_or_404(organization: Organization, scope: Any, pk: uuid.UUID | None) -> Warehouse:
    """The warehouse a request body names, as the caller's scope sees it (404 when they cannot)."""
    found = selectors.warehouses_in_scope(organization, scope).filter(pk=pk).first() if pk else None
    if found is None:
        raise NotFoundError()
    return found


# ---------------------------------------------------------------- item-warehouse policies and type rules (4.2)
POLICY_FIELDS = (
    "item_id", "warehouse_id", "is_allowed", "min_qty", "max_qty", "reorder_point", "reorder_qty", "lead_time_days",
    "default_location_id", "abc_class",
)  # fmt: skip
POLICY_QUANTITIES = ("min_qty", "max_qty", "reorder_point", "reorder_qty")


def _policy_quantities(data: dict[str, Any], current: ItemWarehousePolicy | None = None) -> dict[str, Any]:
    """The quantity columns named in `data`, checked: not negative, and the maximum not below the minimum."""
    out: dict[str, Any] = {}
    for name in POLICY_QUANTITIES:
        if name in data:
            value = data[name]
            if value is not None and Decimal(value) < 0:
                raise _invalid(name, "The quantity cannot be negative.", "পরিমাণ ঋণাত্মক হতে পারে না।", "negative")
            out[name] = value
    low = out.get("min_qty", current.min_qty if current else None)
    high = out.get("max_qty", current.max_qty if current else None)
    if low is not None and high is not None and Decimal(high) < Decimal(low):
        raise _invalid("max_qty", "The maximum is below the minimum.", "সর্বোচ্চ পরিমাণ সর্বনিম্নের কম।", "range")
    return out


def _policy_values(warehouse: Warehouse, data: dict[str, Any], current: ItemWarehousePolicy | None) -> dict[str, Any]:
    out = _policy_quantities(data, current)
    if "is_allowed" in data:
        out["is_allowed"] = bool(data["is_allowed"])
    if "lead_time_days" in data:
        days = data["lead_time_days"]
        if days is not None and int(days) < 0:
            raise _invalid("lead_time_days", "Lead time cannot be negative.", "সময় ঋণাত্মক হতে পারে না।", "negative")
        out["lead_time_days"] = days
    if "abc_class" in data:
        if data["abc_class"] not in ("", None, *AbcClass.values):
            raise _invalid("abc_class", "Choose A, B or C.", "A, B বা C বেছে নিন।", "invalid_choice")
        out["abc_class"] = data["abc_class"] or ""
    if "default_location" in data:
        location = None
        if data["default_location"] is not None:
            location = (
                Location.objects.filter(
                    warehouse=warehouse, pk=data["default_location"], is_active=True, is_virtual=False
                ).first()
                if data["default_location"]
                else None
            )
            if location is None:
                raise _invalid(
                    "default_location",
                    "Choose an active location of this warehouse.",
                    "এই গুদামের একটি সক্রিয় অবস্থান বেছে নিন।",
                    "not_found",
                )
        out["default_location"] = location
    return out


def _policy_snapshot(policy: ItemWarehousePolicy) -> dict[str, Any]:
    return audit.snapshot(policy, POLICY_FIELDS)


@transaction.atomic
def create_item_policy(actor: User | None, warehouse: Warehouse, data: dict[str, Any]) -> ItemWarehousePolicy:
    """One policy per (item, warehouse); the warehouse is the one the caller's scope reaches."""
    warehouse = Warehouse.objects.select_related("organization").get(pk=warehouse.pk)
    organization = warehouse.organization
    _guard_warehouse(actor, warehouse, MANAGE_POLICY)
    data = _clean(data)
    item = masterdata_selectors.items(organization).filter(pk=data["item"], is_active=True).first()
    if item is None:
        raise _invalid("item", "Item not found.", "পণ্য পাওয়া যায়নি।", "not_found")
    if ItemWarehousePolicy.objects.filter(warehouse=warehouse, item=item).exists():
        raise ConflictError(
            "This warehouse already has a policy for this item.",
            message_bn="এই গুদামে এই পণ্যের নীতি আগে থেকেই আছে।",
            code="duplicate_policy",
        )
    values = _policy_values(warehouse, data, None)
    policy = ItemWarehousePolicy(
        organization=organization, item=item, warehouse=warehouse, created_by=actor, updated_by=actor, **values
    )
    _save_new(policy)
    audit.record(
        actor, "warehouses.policy.created", policy, audit.diff({}, _policy_snapshot(policy)),
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return policy


@transaction.atomic
def update_item_policy(actor: User | None, policy: ItemWarehousePolicy, data: dict[str, Any]) -> ItemWarehousePolicy:
    """Everything but the item and the warehouse."""
    policy = ItemWarehousePolicy.objects.select_related("warehouse", "organization").get(pk=policy.pk)
    _guard_warehouse(actor, policy.warehouse, MANAGE_POLICY)
    before = _policy_snapshot(policy)
    for name, value in _policy_values(policy.warehouse, _clean(data), policy).items():
        setattr(policy, name, value)
    policy.updated_by = actor
    policy.save()
    audit.record(
        actor, "warehouses.policy.updated", policy, audit.diff(before, _policy_snapshot(policy)),
        org_unit_id=policy.warehouse.org_unit_id,
    )  # fmt: skip
    return policy


@transaction.atomic
def delete_item_policy(actor: User | None, policy: ItemWarehousePolicy) -> None:
    """Back to the default (and the rule of the item's type). Configuration, not history: the audit entry keeps it."""
    policy = ItemWarehousePolicy.objects.select_related("warehouse", "organization").get(pk=policy.pk)
    _guard_warehouse(actor, policy.warehouse, MANAGE_POLICY)
    before = _policy_snapshot(policy)
    audit.record(
        actor, "warehouses.policy.deleted", policy, audit.diff(before, {}), org_unit_id=policy.warehouse.org_unit_id
    )
    policy.delete()


def _rule_snapshot(rule: ItemTypeWarehouseRule) -> dict[str, Any]:
    return audit.snapshot(rule, ("item_type_id", "warehouse_id", "is_allowed"))


@transaction.atomic
def create_type_rule(actor: User | None, warehouse: Warehouse, data: dict[str, Any]) -> ItemTypeWarehouseRule:
    warehouse = Warehouse.objects.select_related("organization").get(pk=warehouse.pk)
    organization = warehouse.organization
    _guard_warehouse(actor, warehouse, MANAGE_POLICY)
    item_type = masterdata_selectors.item_types(organization).filter(pk=data["item_type"], is_active=True).first()
    if item_type is None:
        raise _invalid("item_type", "Item type not found.", "পণ্যের ধরন পাওয়া যায়নি।", "not_found")
    if ItemTypeWarehouseRule.objects.filter(warehouse=warehouse, item_type=item_type).exists():
        raise ConflictError(
            "This warehouse already has a rule for this item type.",
            message_bn="এই গুদামে এই ধরনের নিয়ম আগে থেকেই আছে।",
            code="duplicate_rule",
        )
    rule = ItemTypeWarehouseRule(
        organization=organization, item_type=item_type, warehouse=warehouse,
        is_allowed=bool(data.get("is_allowed", True)), created_by=actor, updated_by=actor,
    )  # fmt: skip
    _save_new(rule)
    audit.record(
        actor, "warehouses.type_rule.created", rule, audit.diff({}, _rule_snapshot(rule)),
        org_unit_id=warehouse.org_unit_id,
    )  # fmt: skip
    return rule


@transaction.atomic
def update_type_rule(actor: User | None, rule: ItemTypeWarehouseRule, data: dict[str, Any]) -> ItemTypeWarehouseRule:
    rule = ItemTypeWarehouseRule.objects.select_related("warehouse", "organization").get(pk=rule.pk)
    _guard_warehouse(actor, rule.warehouse, MANAGE_POLICY)
    before = _rule_snapshot(rule)
    if "is_allowed" in data:
        rule.is_allowed = bool(data["is_allowed"])
    rule.updated_by = actor
    rule.save()
    audit.record(
        actor, "warehouses.type_rule.updated", rule, audit.diff(before, _rule_snapshot(rule)),
        org_unit_id=rule.warehouse.org_unit_id,
    )  # fmt: skip
    return rule


@transaction.atomic
def delete_type_rule(actor: User | None, rule: ItemTypeWarehouseRule) -> None:
    rule = ItemTypeWarehouseRule.objects.select_related("warehouse", "organization").get(pk=rule.pk)
    _guard_warehouse(actor, rule.warehouse, MANAGE_POLICY)
    audit.record(
        actor, "warehouses.type_rule.deleted", rule, audit.diff(_rule_snapshot(rule), {}),
        org_unit_id=rule.warehouse.org_unit_id,
    )  # fmt: skip
    rule.delete()


# ---------------------------------------------------------------- posting (5.2)
def lock_for_posting(
    organization: Organization, location_ids: Iterable[uuid.UUID], destination_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, Location]:
    """The locations a posting touches, read after their warehouses, themselves and their ancestors are locked until
    the transaction ends. Share locks: postings do not wait for each other, while a status change, a move or a
    deactivation waits for them (and they for it). A destination with a quantity capacity is locked against other
    postings into it too, so two of them cannot both take the last free space. Inside an open transaction only.

    Locations of another organization are simply absent from the result."""
    wanted = set(location_ids)
    found = list(Location.objects.filter(organization=organization, pk__in=wanted))
    warehouse_ids = sorted({location.warehouse_id for location in found})
    chain = sorted(
        {uuid.UUID(part) for location in found for part in location.path.strip("/").split("/") if part} | wanted
    )
    exclusive = set(destination_ids)
    with connection.cursor() as cursor:
        for pk in warehouse_ids:
            cursor.execute("SELECT 1 FROM warehouses_warehouse WHERE id = %s FOR SHARE", [pk])
        for pk in chain:
            row = [pk, organization.pk]
            if pk in exclusive and any(x.pk == pk and x.capacity_qty is not None for x in found):
                cursor.execute(
                    "SELECT 1 FROM warehouses_location WHERE id = %s AND organization_id = %s FOR NO KEY UPDATE", row
                )
            else:
                cursor.execute(
                    "SELECT 1 FROM warehouses_location WHERE id = %s AND organization_id = %s FOR SHARE", row
                )
    locked = Location.objects.select_related("warehouse", "capacity_uom").filter(
        organization=organization, pk__in=wanted
    )
    return {location.pk: location for location in locked}
