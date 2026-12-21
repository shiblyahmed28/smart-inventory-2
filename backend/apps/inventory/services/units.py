"""Lots, and putting units into and taking them out of other units (CONCEPT §27, §28). Neither moves stock."""

from __future__ import annotations

import uuid
from typing import Any

from django.db import IntegrityError, connection, transaction

from apps.masterdata import services as masterdata
from apps.masterdata.models import Item, Tracking
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import ConflictError, NotFoundError, PermissionDeniedError, ValidationFailed
from core.organizations.models import Organization
from core.rbac.selectors import Scope

from ..models import InventoryBalance, InventoryLot, InventoryUnit

LOT_AUDITED = ("item_id", "lot_no", "mfg_date", "expiry_date", "supplier_id", "attributes")
LOT_EDITABLE = ("lot_no", "mfg_date", "expiry_date", "attributes")


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _check_lot(lot: InventoryLot) -> None:
    lot.lot_no = lot.lot_no.strip()
    if not lot.lot_no:
        raise _invalid("lot_no", "A lot number is required.", "লট নম্বর আবশ্যক।", "required")
    if lot.mfg_date and lot.expiry_date and lot.expiry_date < lot.mfg_date:
        raise _invalid("expiry_date", "It expires before it was made.", "তৈরির আগেই মেয়াদ শেষ।")


def _save_lot(lot: InventoryLot) -> None:
    try:
        with transaction.atomic():
            lot.save()
    except IntegrityError:
        raise ConflictError(
            "This item already has a lot with this number.",
            message_bn="এই পণ্যে এই নম্বরের লট আছে।",
            code="duplicate_lot",
        ) from None


@transaction.atomic
def create_lot(actor: User | None, organization: Organization, data: dict[str, Any]) -> InventoryLot:
    item = Item.objects.filter(organization=organization, pk=data["item"]).first()
    if item is None:
        raise NotFoundError()
    if item.tracking_mode == Tracking.BULK:
        raise _invalid("item", "This item has no lots.", "এই পণ্যের লট নেই।", "not_lot_tracked")
    supplier = masterdata.supplier_for_document(organization, data.get("supplier"))
    lot = InventoryLot(
        organization=organization, item=item, lot_no=data["lot_no"], mfg_date=data.get("mfg_date"),
        expiry_date=data.get("expiry_date"), supplier=supplier, attributes=data.get("attributes") or {},
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _check_lot(lot)
    _save_lot(lot)
    audit.record(actor, "inventory.lot.created", lot, audit.diff({}, audit.snapshot(lot, LOT_AUDITED)))
    return lot


def ensure_lot_in_scope(organization_id: uuid.UUID, lot_id: uuid.UUID, scope: Scope | None) -> None:
    """Everybody sees every lot (D-058), but a lot is changed only by someone who reaches all the warehouses that hold
    it (D-061): 403 `scope_too_narrow`."""
    if scope is None or scope.everything:
        return
    rows = InventoryBalance.objects.filter(organization_id=organization_id, lot_id=lot_id)
    if rows.exclude(on_hand=0, reserved=0).exclude(warehouse_id__in=scope.warehouse_ids).exists():
        raise PermissionDeniedError(
            "This lot has stock in a warehouse you may not work in.",
            message_bn="এই লটের মজুত এমন গুদামেও আছে যেখানে আপনার কাজের অনুমতি নেই।",
            code="scope_too_narrow",
        )


@transaction.atomic
def update_lot(actor: User | None, lot: InventoryLot, data: dict[str, Any], scope: Scope | None = None) -> InventoryLot:
    """Number, dates, supplier and attributes. The item never changes."""
    lot = InventoryLot.objects.select_for_update(of=("self",)).select_related("organization").get(pk=lot.pk)
    ensure_lot_in_scope(lot.organization_id, lot.pk, scope)
    before = audit.snapshot(lot, LOT_AUDITED)
    for name in LOT_EDITABLE:
        if name in data:
            setattr(lot, name, data[name])
    if "supplier" in data and data["supplier"] != lot.supplier_id:
        lot.supplier = masterdata.supplier_for_document(lot.organization, data["supplier"])
    _check_lot(lot)
    lot.updated_by = actor
    _save_lot(lot)
    audit.record(actor, "inventory.lot.updated", lot, audit.diff(before, audit.snapshot(lot, LOT_AUDITED)))
    return lot


def _lock(organization_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, InventoryUnit]:
    """One change of the tree at a time per organization (so two cannot close a loop between them), then the rows."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"unit-tree:{organization_id}"])
    rows = InventoryUnit.objects.filter(organization_id=organization_id, pk__in=ids).select_for_update().order_by("pk")
    return {row.pk: row for row in rows}


@transaction.atomic
def attach(actor: User | None, unit: InventoryUnit, parent_id: uuid.UUID) -> InventoryUnit:
    """Put a unit inside another one that is in the same place. 409 `has_parent` when it is already inside one, 400
    `cycle` when the parent is the unit itself or inside it, 409 `not_same_place`."""
    rows = _lock(unit.organization_id, [unit.pk, parent_id])
    child, parent = rows[unit.pk], rows.get(parent_id)
    if parent is None:
        raise NotFoundError()
    if child.parent_unit_id is not None:
        raise ConflictError(
            "The unit is already inside another. Detach it first.",
            message_bn="ইউনিটটি অন্য ইউনিটের ভেতরে আছে। আগে আলাদা করুন।",
            code="has_parent",
        )
    above: InventoryUnit | None = parent
    while above is not None:
        if above.pk == child.pk:
            raise _invalid("parent", "A unit cannot be inside itself.", "ইউনিট নিজের ভেতরে থাকতে পারে না।", "cycle")
        above = above.parent_unit
    if (child.current_warehouse_id, child.current_location_id) != (
        parent.current_warehouse_id,
        parent.current_location_id,
    ):
        raise ConflictError(
            "Both units must be in the same place.",
            message_bn="দুটি ইউনিট একই জায়গায় থাকতে হবে।",
            code="not_same_place",
        )
    child.parent_unit, child.updated_by = parent, actor
    child.save(update_fields=["parent_unit", "updated_by", "updated_at"])
    audit.record(actor, "inventory.unit.attached", child, {"after": {"parent": parent.oid}})
    return child


@transaction.atomic
def detach(actor: User | None, unit: InventoryUnit) -> InventoryUnit:
    child = _lock(unit.organization_id, [unit.pk])[unit.pk]
    if child.parent_unit is None:
        raise ConflictError(
            "The unit is not inside another.", message_bn="ইউনিটটি কোনো ইউনিটের ভেতরে নেই।", code="no_parent"
        )
    was = child.parent_unit.oid
    child.parent_unit, child.updated_by = None, actor
    child.save(update_fields=["parent_unit", "updated_by", "updated_at"])
    audit.record(actor, "inventory.unit.detached", child, {"before": {"parent": was}, "after": {"parent": None}})
    return child


def lock_unit(organization_id: uuid.UUID, unit_id: uuid.UUID) -> None:
    """For a caller that must hold the unit before its own rows, in the order posting takes them."""
    InventoryUnit.objects.filter(organization_id=organization_id, pk=unit_id).select_for_update().first()


@transaction.atomic
def set_custodian(actor: User | None, organization_id: uuid.UUID, unit_id: uuid.UUID, party_id: uuid.UUID) -> None:
    """A unit handed from one holder to another without any stock moving (custody, 9.6)."""
    unit = InventoryUnit.objects.select_for_update().get(organization_id=organization_id, pk=unit_id)
    before = str(unit.custodian_party_id)
    unit.custodian_party_id, unit.updated_by = party_id, actor
    unit.save(update_fields=["custodian_party", "updated_by", "updated_at"])
    audit.record(
        actor, "inventory.unit.handed_over", unit, {"before": {"party": before}, "after": {"party": str(party_id)}}
    )
