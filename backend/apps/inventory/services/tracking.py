"""Lots and serialized units inside a posting (5.4). Called only by `services/posting.py`, in its transaction.

* a LOT item needs one of its lots; a BULK item takes neither a lot nor a unit;
* a SERIALIZED line is one unit of quantity 1; an incoming line without a unit creates it (new OID and barcode);
* a unit that changes place takes everything inside it along; a unit inside another only moves with it (detaching is
  an explicit action, `services/units.py`);
* the unit's official place and status follow the movements. `last_detected_*` is never written here."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.masterdata.models import Tracking
from core.accounts.models import User
from core.common.exceptions import ConflictError, NotFoundError, UnprocessableError, ValidationFailed
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_selectors
from core.settings_registry import services as settings_services

from ..models import InventoryLot, InventoryUnit
from . import identifiers

OID_SERIES = "inventory.unit"
OID_PREFIX_SETTING = "inventory.oid_prefix"
# the only postings that bring a unit into existence
CREATES_UNITS = {"OPENING", "RECEIPT", "ADJUSTMENT", "AUDIT_ADJUSTMENT"}


def _invalid(field: str, en: str, bn: str, code: str) -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _refused(field: str, en: str, bn: str, code: str) -> UnprocessableError:
    return UnprocessableError(en, message_bn=bn, code=code, details=[{"field": field, "code": code, "message": en}])


def lock_units(organization: Organization, unit_ids: set[uuid.UUID]) -> dict[uuid.UUID, InventoryUnit]:
    """The named units and everything inside them, locked until the transaction ends."""
    found: dict[uuid.UUID, InventoryUnit] = {}
    wanted = InventoryUnit.objects.for_org(organization).filter(pk__in=unit_ids)
    while True:
        rows = list(wanted.select_related("item__base_uom", "status").select_for_update(of=("self",)).order_by("pk"))
        rows = [row for row in rows if row.pk not in found]
        if not rows:
            return found
        found.update({row.pk: row for row in rows})
        wanted = InventoryUnit.objects.for_org(organization).filter(parent_unit_id__in=[row.pk for row in rows])


def _moves(line: Any) -> bool:
    return bool(line.from_location_id != line.to_location_id)


def with_contents(lines: Sequence[Any], units: dict[uuid.UUID, InventoryUnit]) -> list[Any]:
    """The lines of the request, followed by one line for every unit inside a unit that changes place."""
    result = list(lines)
    named = {line.unit_id for line in lines if line.unit_id}
    children: dict[uuid.UUID, list[InventoryUnit]] = {}
    for unit in units.values():
        if unit.parent_unit_id:
            children.setdefault(unit.parent_unit_id, []).append(unit)
    for line in result:  # grows while it is walked: boxes inside boxes
        if line.unit_id is None or not _moves(line):
            continue
        for child in sorted(children.get(line.unit_id, []), key=lambda u: u.oid):
            if child.pk in named:
                continue
            named.add(child.pk)
            to_status = line.to_status_id
            if line.from_location_id and line.from_status_id == line.to_status_id:
                to_status = child.status_id  # moved, not restated: it keeps its own status
            result.append(
                replace(
                    line,
                    item_id=child.item_id,
                    qty=1,
                    uom_id=child.item.base_uom_id,
                    lot_id=child.lot_id,
                    unit_id=child.pk,
                    unit_cost=None,
                    serial_no="",
                    remarks="",
                    cascaded=True,
                    reservation_id=None,
                    pool_id=None,  # its own; where the move names a new one, it goes along
                    grade_id=None,
                    from_status_id=child.status_id if line.from_location_id else None,
                    to_status_id=to_status if line.to_location_id else None,
                )
            )
    return result


def check_structure(lines: Sequence[Any], units: dict[uuid.UUID, InventoryUnit]) -> None:
    """One line per unit; nothing arrives that is already in stock; a unit and what is in it stay together."""
    moving: dict[uuid.UUID, Any] = {}
    seen: set[uuid.UUID] = set()
    for number, line in enumerate(lines):
        unit_id = line.unit_id
        if unit_id is None or unit_id not in units:
            continue
        field = f"lines[{number}]"
        if unit_id in seen:
            raise _invalid(field, "A unit is on two lines.", "একটি ইউনিট দুই লাইনে আছে।", "duplicate_unit")
        seen.add(unit_id)
        unit = units[unit_id]
        if line.source is None and unit.current_location_id is not None:
            raise _refused(
                field, f"{unit.oid} is already in stock.", f"{unit.oid} ইতিমধ্যে মজুতে আছে।", "unit_in_stock"
            )
        if line.source is None or line.target is None or line.source.pk != line.target.pk:
            moving[unit_id] = line
    contents: dict[uuid.UUID, list[uuid.UUID]] = {}
    for u in units.values():
        if u.parent_unit_id is not None:
            contents.setdefault(u.parent_unit_id, []).append(u.pk)
    for unit_id, line in moving.items():
        unit = units[unit_id]
        parent = unit.parent_unit_id
        if parent is not None and (parent not in moving or moving[parent].target != line.target):
            raise _refused(
                "lines",
                f"{unit.oid} is inside another unit. Detach it first.",
                f"{unit.oid} অন্য ইউনিটের ভেতরে আছে। আগে আলাদা করুন।",
                "unit_has_parent",
            )
        if any(pk not in moving for pk in contents.get(unit_id, ())):
            raise _refused(
                "lines",
                f"Something is inside {unit.oid} that this document does not move. Detach it first.",
                f"{unit.oid}-এর ভেতরে এমন কিছু আছে যা এই নথিতে সরছে না। আগে আলাদা করুন।",
                "unit_has_children",
            )


def resolve(
    organization: Organization, txn_type: str, lines: list[Any], units: dict[uuid.UUID, InventoryUnit],
    actor: User | None, day: date,
) -> list[Any]:  # fmt: skip
    """Check each checked line against its item's tracking mode, fill in the lot of a unit and create the new units."""
    lot_ids = {x.lot_id for x in lines if x.lot_id}
    lots = {x.pk: x for x in InventoryLot.objects.for_org(organization).filter(pk__in=lot_ids)}
    result, new = [], []
    for number, line in enumerate(lines):
        field = f"lines[{number}]"
        mode = line.item.tracking_mode
        if (line.lot_id and line.lot_id not in lots) or (line.unit_id and line.unit_id not in units):
            raise NotFoundError()
        if mode != Tracking.SERIALIZED and (line.unit_id or line.serial_no):
            raise _invalid(
                f"{field}.unit_id", "This item is not serialized.", "এই পণ্যটি সিরিয়ালযুক্ত নয়।", "not_serialized"
            )
        if mode == Tracking.BULK and line.lot_id:
            raise _invalid(f"{field}.lot_id", "This item has no lots.", "এই পণ্যের লট নেই।", "not_lot_tracked")
        if line.lot_id and lots[line.lot_id].item_id != line.item.pk:
            raise _invalid(f"{field}.lot_id", "The lot is of another item.", "লটটি অন্য পণ্যের।", "wrong_item")
        if line.unit_id and units[line.unit_id].item_id != line.item.pk:
            raise _invalid(f"{field}.unit_id", "The unit is of another item.", "ইউনিটটি অন্য পণ্যের।", "wrong_item")
        if mode != Tracking.SERIALIZED:
            if mode == Tracking.LOT and not line.lot_id:
                raise _invalid(f"{field}.lot_id", "A lot is required.", "লট আবশ্যক।", "lot_required")
            result.append(line)
            continue
        if line.base_qty != 1:
            raise _invalid(
                f"{field}.qty", "A serialized line is one unit.", "সিরিয়ালযুক্ত লাইনে একটিই ইউনিট।", "serialized_qty"
            )
        if line.unit_id is None:
            if line.source is not None or txn_type not in CREATES_UNITS:
                raise _invalid(f"{field}.unit_id", "Say which unit.", "কোন ইউনিট তা দিন।", "unit_required")
            new.append(number)
            result.append(line)
            continue
        unit = units[line.unit_id]
        if line.serial_no:
            raise _invalid(f"{field}.serial_no", "The unit has its serial.", "ইউনিটের সিরিয়াল আছে।", "not_allowed")
        if line.lot_id and line.lot_id != unit.lot_id:
            raise _invalid(f"{field}.lot_id", "The unit is not of this lot.", "ইউনিটটি এই লটের নয়।", "wrong_lot")
        result.append(replace(line, lot_id=unit.lot_id))
    for number in new:  # after every line is checked, so a refused document takes no OID
        unit = _create(organization, result[number], actor, day, f"lines[{number}]")
        units[unit.pk] = unit
        result[number] = replace(result[number], unit_id=unit.pk)
    return result


def _create(organization: Organization, line: Any, actor: User | None, day: date, field: str) -> InventoryUnit:
    prefix = str(settings_selectors.get(OID_PREFIX_SETTING, org=organization))
    oid = settings_services.next_number(
        organization, OID_SERIES, day, default_prefix=prefix, prefix=prefix, warehouse_id=line.target.warehouse_id
    )
    try:
        with transaction.atomic():
            unit = InventoryUnit.objects.create(
                organization=organization, item=line.item, lot_id=line.lot_id, oid=oid,
                serial_no=line.serial_no.strip(), status=line.to_status, current_warehouse=line.target.warehouse,
                created_by=actor, updated_by=actor,
            )  # fmt: skip
    except IntegrityError as error:
        if "inventory_unit_serial_uniq" not in str(error):
            raise
        message = "A unit of this item already has this serial number. Receive that unit instead."
        raise ConflictError(
            message,
            message_bn="এই পণ্যের একটি ইউনিটের এই সিরিয়াল নম্বর আছে। সেই ইউনিটটি গ্রহণ করুন।",
            code="duplicate_serial",
            details=[{"field": f"{field}.serial_no", "code": "duplicate_serial", "message": message}],
        ) from None
    identifiers.create_internal(organization, "UNIT", unit.pk, unit.oid, actor)
    return unit


def record(
    lines: Sequence[Any], units: dict[uuid.UUID, InventoryUnit], costs: dict[uuid.UUID, Any],
    custodian_id: uuid.UUID | None, txn: Any, actor: User | None,
) -> None:  # fmt: skip
    """After the movements: where each unit officially is now, and when each lot first arrived.

    `costs` holds the value of the units this posting created. Only the official fields are written."""
    now = timezone.now()
    alike: dict[tuple[tuple[str, Any], ...], list[uuid.UUID]] = {}  # units that change alike change together
    for line in lines:
        if line.unit_id is not None:
            place = line.target or line.source
            change: dict[str, Any] = {
                "current_location": line.target,
                "current_warehouse_id": place.warehouse_id,
                "status": line.to_status or line.from_status,
                "updated_at": now,
                "updated_by": actor,
            }
            if line.source is None:
                change["custodian_party_id"] = None
            elif line.target is None:
                change["custodian_party_id"] = custodian_id
            if line.unit_id in costs:
                change["acquired_cost"] = costs[line.unit_id]
            alike.setdefault(tuple(change.items()), []).append(line.unit_id)
    for values, unit_ids in alike.items():
        InventoryUnit.objects.filter(pk__in=unit_ids).update(**dict(values))
    arrived = {x.lot_id for x in lines if x.lot_id and x.source is None}
    InventoryLot.objects.filter(pk__in=arrived, received_txn__isnull=True).update(received_txn=txn, updated_at=now)
