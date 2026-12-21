"""Identifiers (CONCEPT §30, §31): one table for every way of recognising stock or a place.

Every unit and location gets an **internal** barcode that is authoritative and cannot be switched off. Its value is
the unit's OID, or `LOC-` and twelve characters of the location's key: a location's code can change when it is moved,
its printed label must not. External identifiers (a manufacturer's barcode, an RFID tag) are added by people."""

from __future__ import annotations

import re
import uuid
from collections.abc import Collection, Iterable
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import QuerySet

from apps.masterdata.models import Item
from apps.warehouses.models import Location
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import ConflictError, NotFoundError, ValidationFailed
from core.organizations.models import Organization
from core.rbac.selectors import Scope
from core.settings_registry import selectors as settings_selectors

from ..models import IdentifierTarget, IdentifierTechnology, InventoryIdentifier, InventoryLot, InventoryUnit
from . import units

INTERNAL_TECHNOLOGY = IdentifierTechnology.BARCODE
INTERNAL_SYMBOLOGY = "CODE128"
AUDITED = ("target_type", "target_id", "technology", "value", "symbology", "is_primary", "is_active")


def location_value(location_id: uuid.UUID) -> str:
    return f"LOC-{location_id.hex[-12:].upper()}"


def _internal(organization_id: uuid.UUID, target: str, target_id: uuid.UUID, value: str, actor: User | None) -> Any:
    return InventoryIdentifier(
        organization_id=organization_id, target_type=target, target_id=target_id, technology=INTERNAL_TECHNOLOGY,
        value=value, symbology=INTERNAL_SYMBOLOGY, is_primary=True, is_internal=True, created_by=actor,
        updated_by=actor,
    )  # fmt: skip


def create_internal(
    organization: Organization, target: str, target_id: uuid.UUID, value: str, actor: User | None
) -> None:
    _internal(organization.pk, target, target_id, value, actor).save()


def on_locations_created(actor: User | None, locations: Iterable[Location]) -> None:
    """The warehouses app calls this for every location it makes, in the same transaction."""
    InventoryIdentifier.objects.bulk_create(
        [_internal(x.organization_id, IdentifierTarget.LOCATION, x.pk, location_value(x.pk), actor) for x in locations]
    )


def _invalid(field: str, en: str, bn: str, code: str) -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def primary_values(organization: Organization, target: str, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The barcode each of these targets is scanned by: its internal one, else none."""
    rows = InventoryIdentifier.objects.for_org(organization).filter(
        target_type=target, target_id__in=ids, is_internal=True, is_active=True, technology=INTERNAL_TECHNOLOGY
    )
    return dict(rows.values_list("target_id", "value"))


@transaction.atomic
def ensure_internal(
    actor: User | None, organization: Organization, target: str, target_id: uuid.UUID, preferred: str
) -> str:
    """The internal barcode of an item or lot, made the first time a label needs it (units and locations get theirs when
    they are created): `preferred` when it can be a Code 128 and nothing else uses it. It becomes the primary
    identifier (D-062)."""
    found = primary_values(organization, target, [target_id])
    if found:
        return found[target_id]
    prefix = {IdentifierTarget.ITEM: "ITM", IdentifierTarget.LOT: "LOT"}[IdentifierTarget(target)]
    fallback = f"{prefix}-{target_id.hex[-12:].upper()}"
    usable = preferred and preferred.isascii() and preferred.isprintable() and len(preferred) <= 40
    InventoryIdentifier.objects.for_org(organization).filter(
        target_type=target, target_id=target_id, is_primary=True
    ).update(is_primary=False)
    for value in (preferred, fallback) if usable else (fallback,):
        try:
            with transaction.atomic():
                create_internal(organization, target, target_id, value, actor)
            return value
        except IntegrityError:  # taken, or made by a concurrent print
            found = primary_values(organization, target, [target_id])
            if found:
                return found[target_id]
    raise ConflictError(
        "No barcode could be made for this record.",
        message_bn="এই রেকর্ডের বারকোড তৈরি করা যায়নি।",
        code="duplicate_identifier",
    )


def check_target(organization: Organization, target: str, target_id: uuid.UUID, scope: Scope | None) -> None:
    """The target is the organization's and, when it sits in a warehouse, in the caller's scope; else 404."""
    queries: dict[IdentifierTarget, QuerySet[Any]] = {
        IdentifierTarget.ITEM: Item.objects.filter(organization=organization),
        IdentifierTarget.LOT: InventoryLot.objects.for_org(organization),
        IdentifierTarget.UNIT: InventoryUnit.objects.for_org(organization),
        IdentifierTarget.LOCATION: Location.objects.filter(organization=organization),
    }
    rows = queries[IdentifierTarget(target)].filter(pk=target_id)
    if scope is not None and not scope.everything:
        if target == IdentifierTarget.UNIT:
            rows = rows.filter(current_warehouse_id__in=scope.warehouse_ids)
        elif target == IdentifierTarget.LOCATION:
            rows = rows.filter(warehouse_id__in=scope.warehouse_ids)
    if not rows.exists():
        raise NotFoundError()


def _check_value(organization: Organization, value: str) -> str:
    value = value.strip()
    if not value:
        raise _invalid("value", "A value is required.", "মান আবশ্যক।", "required")
    prefix = re.escape(str(settings_selectors.get("inventory.oid_prefix", org=organization)))
    if re.match(rf"^((LOC|ITM|LOT)-[0-9A-F]{{12}}|{prefix}-\d{{4}}-\d{{6,}})$", value):
        raise _invalid(
            "value",
            "This looks like an internal code, which only the system creates.",
            "এটি অভ্যন্তরীণ কোডের মতো, যা কেবল সিস্টেম তৈরি করে।",
            "reserved",
        )
    return value


@transaction.atomic
def register(
    actor: User | None, organization: Organization, data: dict[str, Any], scope: Scope | None = None
) -> InventoryIdentifier:
    """Add an external identifier. 409 `duplicate_identifier` while another active one of the same technology has the
    value. A new primary one takes over from the old, except from an internal barcode: that stays primary (D-062),
    409 `internal_is_primary`."""
    check_target(organization, data["target_type"], data["target_id"], scope)
    if data["target_type"] == "LOT":
        units.ensure_lot_in_scope(organization.pk, data["target_id"], scope)
    value = _check_value(organization, data["value"])
    primary = bool(data.get("is_primary", False))
    if primary:
        on_target = InventoryIdentifier.objects.for_org(organization).filter(
            target_type=data["target_type"], target_id=data["target_id"]
        )
        if on_target.filter(is_internal=True, is_active=True).exists():
            raise ConflictError(
                "The internal barcode stays the primary identifier.",
                message_bn="অভ্যন্তরীণ বারকোডই প্রধান শনাক্তকারী থাকে।",
                code="internal_is_primary",
            )
        on_target.filter(is_primary=True).update(is_primary=False)
    try:
        with transaction.atomic():
            row = InventoryIdentifier.objects.create(
                organization=organization, target_type=data["target_type"], target_id=data["target_id"],
                technology=data["technology"], value=value, symbology=data.get("symbology", ""), is_primary=primary,
                created_by=actor, updated_by=actor,
            )  # fmt: skip
    except IntegrityError:
        raise ConflictError(
            "This identifier is already in use.",
            message_bn="এই শনাক্তকারী ইতিমধ্যে ব্যবহৃত হচ্ছে।",
            code="duplicate_identifier",
        ) from None
    audit.record(actor, "inventory.identifier.created", row, audit.diff({}, audit.snapshot(row, AUDITED)))
    return row


@transaction.atomic
def deactivate(actor: User | None, identifier: InventoryIdentifier) -> InventoryIdentifier:
    """Free the value for another target. An internal identifier stays (409 `internal_identifier`)."""
    row = InventoryIdentifier.objects.select_for_update().get(pk=identifier.pk)
    if row.is_internal:
        raise ConflictError(
            "An internal barcode cannot be deactivated.",
            message_bn="অভ্যন্তরীণ বারকোড নিষ্ক্রিয় করা যায় না।",
            code="internal_identifier",
        )
    if row.is_active:
        before = audit.snapshot(row, AUDITED)
        row.is_active, row.is_primary, row.updated_by = False, False, actor
        row.save()
        audit.record(
            actor, "inventory.identifier.deactivated", row, audit.diff(before, audit.snapshot(row, AUDITED))
        )  # fmt: skip
    return row
