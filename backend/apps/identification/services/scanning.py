"""What a scanned value names (CONCEPT §33, §34). Identifying only: nothing is changed."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from django.db.models import QuerySet

from apps.inventory import selectors as inventory_selectors
from apps.masterdata import selectors as masterdata_selectors
from apps.warehouses import selectors as warehouse_selectors
from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope
from core.settings_registry import selectors as settings_selectors

from .codes import QR_PREFIX

VIEW = "inventory.stock.view"
TYPES = ("ITEM", "LOT", "UNIT", "LOCATION")


@dataclass(frozen=True)
class Found:
    target_type: str
    value: str
    item_id: uuid.UUID | None = None
    item_code: str = ""
    item_name_en: str = ""
    item_name_bn: str = ""
    tracking_mode: str = ""
    lot_id: uuid.UUID | None = None
    lot_no: str = ""
    unit_id: uuid.UUID | None = None
    oid: str = ""
    location_id: uuid.UUID | None = None
    location_code: str = ""
    warehouse_id: uuid.UUID | None = None


def clean(organization: Organization, raw: str) -> tuple[str, str]:
    """The value without what the scanner adds, and the target type when it is one of our QR codes."""
    value = raw.strip()
    for part, strip in (("prefix", str.removeprefix), ("suffix", str.removesuffix)):
        extra = str(settings_selectors.get(f"identification.scan_{part}", org=organization))
        if extra:
            value = strip(value, extra)
    pieces = value.split(":", 2)
    if len(pieces) == 3 and pieces[0] == QR_PREFIX and pieces[1] in TYPES:
        return pieces[2], pieces[1]
    return value, ""


def _item_fields(organization: Organization, item_id: uuid.UUID) -> dict[str, object]:
    item = masterdata_selectors.items(organization).filter(pk=item_id).first()
    if item is None:
        raise NotFoundError()
    return {
        "item_id": item.pk,
        "item_code": item.code,
        "item_name_en": item.name_en,
        "item_name_bn": item.name_bn,
        "tracking_mode": item.tracking_mode,
    }


def _there(rows: QuerySet[Any], pk: uuid.UUID) -> Any:
    """An identifier points at its target by a bare id: a target that is gone is simply not found."""
    row = rows.filter(pk=pk).first()
    if row is None:
        raise NotFoundError()
    return row


def resolve(actor: User, organization: Organization, raw: str) -> Found:
    """404 for a value nothing has, and the same 404 for something in a warehouse the caller may not see."""
    value, expected = clean(organization, raw)
    if not value:
        raise NotFoundError()
    rows = inventory_selectors.identifiers(organization).filter(
        value=value, is_active=True, technology__in=("BARCODE", "QR")
    )
    if expected:
        rows = rows.filter(target_type=expected)
    row = rows.order_by("-is_internal", "technology").first()
    if row is not None:
        target, target_id = str(row.target_type), row.target_id
    else:
        # an item that has no label yet is still found by its SKU
        item = masterdata_selectors.items(organization).filter(code=value, is_active=True).first()
        if item is None or expected not in ("", "ITEM"):
            raise NotFoundError()
        target, target_id = "ITEM", item.pk

    scope = effective_scope(actor, organization, VIEW)

    def reachable(warehouse_id: uuid.UUID | None) -> None:
        if not scope.everything and warehouse_id not in scope.warehouse_ids:
            raise NotFoundError()

    if target == "ITEM":
        return Found(target, value, **_item_fields(organization, target_id))  # type: ignore[arg-type]
    if target == "LOT":
        lot = _there(inventory_selectors.lots(organization), target_id)
        fields = _item_fields(organization, lot.item_id)
        return Found(target, value, lot_id=lot.pk, lot_no=lot.lot_no, **fields)  # type: ignore[arg-type]
    if target == "UNIT":
        unit = _there(inventory_selectors.units(organization), target_id)
        reachable(unit.current_warehouse_id)
        return Found(
            target,
            value,
            unit_id=unit.pk,
            oid=unit.oid,
            lot_id=unit.lot_id,
            lot_no=unit.lot.lot_no if unit.lot else "",
            location_id=unit.current_location_id,
            warehouse_id=unit.current_warehouse_id,
            **_item_fields(organization, unit.item_id),  # type: ignore[arg-type]
        )
    place = _there(warehouse_selectors.locations(organization), target_id)
    reachable(place.warehouse_id)
    return Found(
        target, value, location_id=place.pk, location_code=place.full_code, warehouse_id=place.warehouse_id
    )  # fmt: skip
