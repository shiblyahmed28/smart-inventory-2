"""Label templates: the three every organization starts with, and changes to them."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction

from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import ConflictError, ValidationFailed
from core.organizations.models import Organization

from ..models import LabelLanguage, LabelTemplate, Layout, Symbology

# What a label can show besides the code picture. A field with nothing to say for a target is left out.
FIELDS = ("name", "value", "code", "sku", "category", "lot_no", "expiry_date", "serial_no", "location_path")
AUDITED = (
    "code", "name_en", "name_bn", "layout", "width_mm", "height_mm", "columns", "rows", "symbology", "language",
    "fields", "is_active",
)  # fmt: skip
A4 = (Decimal(210), Decimal(297))
DEFAULTS: tuple[dict[str, Any], ...] = (
    {
        "code": "SMALL", "name_en": "Small 50 x 25 mm", "name_bn": "ছোট ৫০ x ২৫ মিমি", "layout": Layout.SINGLE,
        "width_mm": 50, "height_mm": 25, "symbology": Symbology.CODE128, "fields": ["name", "value"],
    },
    {
        "code": "LARGE", "name_en": "Large 100 x 50 mm", "name_bn": "বড় ১০০ x ৫০ মিমি", "layout": Layout.SINGLE,
        "width_mm": 100, "height_mm": 50, "symbology": Symbology.BOTH,
        "fields": ["name", "value", "sku", "category", "lot_no", "expiry_date", "serial_no", "location_path"],
    },
    {
        "code": "A4-3X8", "name_en": "A4 sheet, 3 x 8", "name_bn": "A4 পাতা, ৩ x ৮", "layout": Layout.SHEET,
        "width_mm": 70, "height_mm": Decimal("37.12"), "columns": 3, "rows": 8, "symbology": Symbology.CODE128,
        "fields": ["name", "value", "lot_no", "expiry_date"],
    },
)  # fmt: skip


def ensure_default_templates(organization: Organization) -> int:
    have = set(LabelTemplate.objects.for_org(organization).values_list("code", flat=True))
    missing = [
        LabelTemplate(organization=organization, language=LabelLanguage.BOTH, **row)
        for row in DEFAULTS
        if row["code"] not in have
    ]
    LabelTemplate.objects.bulk_create(missing, ignore_conflicts=True)
    return len(missing)


def _invalid(field: str, en: str, bn: str) -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": "invalid", "message": en}])


def check(template: LabelTemplate) -> LabelTemplate:
    """The rules a template keeps, saved or only previewed."""
    if not template.fields or len(set(template.fields)) != len(template.fields) or set(template.fields) - set(FIELDS):
        raise _invalid("fields", "Choose the fields to print, each once.", "কোন ঘরগুলো ছাপবে তা একবার করে বেছে নিন।")
    for name, low, high in (("width_mm", 20, 210), ("height_mm", 15, 297), ("columns", 1, 8), ("rows", 1, 20)):
        if not low <= getattr(template, name) <= high:
            raise _invalid(name, f"Between {low} and {high}.", f"{low} থেকে {high} এর মধ্যে।")
    if template.layout == Layout.SINGLE:
        template.columns, template.rows = 1, 1
    else:
        if template.width_mm * template.columns > A4[0]:
            raise _invalid("columns", "The columns are wider than an A4 page.", "কলামগুলো A4 পাতার চেয়ে চওড়া।")
        if template.height_mm * template.rows > A4[1]:
            raise _invalid("rows", "The rows are taller than an A4 page.", "সারিগুলো A4 পাতার চেয়ে লম্বা।")
    return template


def _save(template: LabelTemplate) -> LabelTemplate:
    try:
        with transaction.atomic():
            template.save()
    except IntegrityError:
        raise ConflictError(
            "A template with this code exists.", message_bn="এই কোডের টেমপ্লেট আছে।", code="duplicate_code"
        ) from None
    return template


@transaction.atomic
def create(actor: User, organization: Organization, data: dict[str, Any]) -> LabelTemplate:
    template = check(LabelTemplate(organization=organization, created_by=actor, updated_by=actor, **data))
    _save(template)
    audit.record(
        actor, "identification.template.created", template, audit.diff({}, audit.snapshot(template, AUDITED))
    )  # fmt: skip
    return template


@transaction.atomic
def update(actor: User, template: LabelTemplate, data: dict[str, Any], if_match: str | None) -> LabelTemplate:
    row = LabelTemplate.objects.select_for_update().get(pk=template.pk)
    row.check_if_match(if_match)
    before = audit.snapshot(row, AUDITED)
    for name, value in data.items():
        setattr(row, name, value)
    row.updated_by = actor
    _save(check(row))
    audit.record(
        actor, "identification.template.updated", row, audit.diff(before, audit.snapshot(row, AUDITED))
    )  # fmt: skip
    return row
