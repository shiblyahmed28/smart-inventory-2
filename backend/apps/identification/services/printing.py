"""Printing labels: which targets the caller may print, what each label says, and the print record."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from django.db import transaction

from apps.inventory import selectors as inventory_selectors
from apps.inventory.services import identifiers
from apps.masterdata import selectors as masterdata_selectors
from apps.warehouses import selectors as warehouse_selectors
from core.accounts.models import User
from core.common.adapters import registry
from core.common.exceptions import NotFoundError, ValidationFailed
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from ..adapters import Label, LabelPrinterAdapter, Rendered
from ..models import LabelPrintJob, LabelTemplate
from .codes import qr_payload

PRINT = "identification.label.print"
TYPES = ("ITEM", "LOT", "UNIT", "LOCATION")
MAX_LABELS = 1000


@dataclass(frozen=True)
class Target:
    type: str
    id: uuid.UUID


def _invalid(field: str, en: str, bn: str) -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": "invalid", "message": en}])


def _describe(actor: User, organization: Organization, target: Target) -> Label:
    """The label of a target already checked to be the caller's to print. Items and lots get their barcode here."""
    text: dict[str, tuple[str, str]] = {}  # field -> (English, Bangla)

    def put(name: str, en: object, bn: object = "") -> None:
        if en:
            text[name] = (str(en), str(bn or en))

    def item_fields(item_id: uuid.UUID) -> str:
        item = masterdata_selectors.items(organization).select_related("category").get(pk=item_id)
        put("name", item.name_en, item.name_bn)
        put("sku", item.code)
        put("code", item.code)
        put("category", item.category.name_en, item.category.name_bn)
        return str(item.code)

    if target.type == "ITEM":
        sku = item_fields(target.id)
        value = identifiers.ensure_internal(actor, organization, "ITEM", target.id, sku)
    elif target.type == "LOT":
        lot = inventory_selectors.lots(organization).get(pk=target.id)
        item_fields(lot.item_id)
        put("lot_no", lot.lot_no)
        put("expiry_date", lot.expiry_date.isoformat() if lot.expiry_date else "")
        value = identifiers.ensure_internal(actor, organization, "LOT", lot.pk, "")
    elif target.type == "UNIT":
        unit = inventory_selectors.units(organization).get(pk=target.id)
        item_fields(unit.item_id)
        put("code", unit.oid)
        put("serial_no", unit.serial_no)
        if unit.lot:
            put("lot_no", unit.lot.lot_no)
            put("expiry_date", unit.lot.expiry_date.isoformat() if unit.lot.expiry_date else "")
        value = identifiers.primary_values(organization, "UNIT", [unit.pk]).get(unit.pk, unit.oid)
    else:
        place = warehouse_selectors.locations(organization).select_related("warehouse").get(pk=target.id)
        put("name", place.name_en, place.name_bn)
        put("code", place.full_code)
        put("location_path", f"{place.warehouse.code} / {place.full_code}")
        value = identifiers.primary_values(organization, "LOCATION", [place.pk]).get(
            place.pk, identifiers.location_value(place.pk)
        )
    put("value", value)
    return Label(value=value, qr=qr_payload(target.type, value), text=text)


@transaction.atomic
def print_labels(
    actor: User,
    organization: Organization,
    template: LabelTemplate,
    targets: Sequence[Target],
    fmt: str,
    copies: int = 1,
) -> tuple[Rendered, LabelPrintJob]:
    """All or nothing: one target outside the caller's scope, or of another organization, is 404."""
    wanted = list(dict.fromkeys(targets))
    if not wanted:
        raise _invalid("targets", "Choose what to print.", "কী ছাপবেন বেছে নিন।")
    if len(wanted) * copies > MAX_LABELS:
        raise _invalid("copies", f"At most {MAX_LABELS} labels at a time.", f"একবারে সর্বোচ্চ {MAX_LABELS}টি লেবেল।")
    if not template.is_active:
        raise _invalid("template", "This template is not in use.", "এই টেমপ্লেট আর ব্যবহৃত হয় না।")
    scope = effective_scope(actor, organization, PRINT)
    for target in wanted:
        if target.type not in TYPES:
            raise NotFoundError()
        identifiers.check_target(organization, target.type, target.id, scope)
    labels = [_describe(actor, organization, target) for target in wanted]
    printer = registry.get("label_printer")
    assert isinstance(printer, LabelPrinterAdapter)
    rendered = printer.render(template, [label for label in labels for _ in range(copies)], fmt)
    job = LabelPrintJob.objects.create(
        organization=organization,
        template=template,
        format=fmt,
        targets=[{"type": t.type, "id": str(t.id), "value": x.value} for t, x in zip(wanted, labels, strict=True)],
        copies=copies,
        label_count=len(wanted) * copies,
        created_by=actor,
        updated_by=actor,
    )
    return rendered, job


SAMPLE = Label(
    value="INV-2026-000001",
    qr=qr_payload("UNIT", "INV-2026-000001"),
    text={
        "name": ("Sample item", "নমুনা পণ্য"),
        "value": ("INV-2026-000001", "INV-2026-000001"),
        "code": ("ITM-00001", "ITM-00001"),
        "sku": ("ITM-00001", "ITM-00001"),
        "category": ("Stationery", "মনিহারি"),
        "lot_no": ("LOT-A1", "LOT-A1"),
        "expiry_date": ("2027-06-30", "2027-06-30"),
        "serial_no": ("SN-12345", "SN-12345"),
        "location_path": ("WH-A / A-01-02", "WH-A / A-01-02"),
    },
)
