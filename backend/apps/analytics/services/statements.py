"""The monthly stock statement of a snapshot, as one person may see it (8.6, AGENTS.md invariant 12): per warehouse,
then consolidated over those warehouses. Files are kept by what the reach is, so people who see the same get the same
file."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db.models import F, QuerySet, Sum
from django.utils import timezone

from apps.masterdata import selectors as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.common.digits import bangla_digits
from core.common.exceptions import NotFoundError
from core.files import selectors as files
from core.notifications.registry import Attached
from core.organizations import selectors as organizations
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from ..models import MonthlySnapshot, SnapshotLine
from ..reports import render
from ..reports.base import MONEY, QUANTITY, STOCK_VIEW, VALUE_VIEW, Column

SNAPSHOT_VIEW = "analytics.snapshot.view"
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
MONTHS = {
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"),
    "bn": ("জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর",
           "নভেম্বর", "ডিসেম্বর"),
}  # fmt: skip
QUANTITIES = ("opening_qty", "in_qty", "out_qty", "closing_qty")
VALUES = ("opening_value", "in_value", "out_value", "revaluation_value", "closing_value")


def month_name(snapshot: MonthlySnapshot, language: str) -> str:
    name = MONTHS["bn" if language == "bn" else "en"][snapshot.period_start.month - 1]
    year = str(snapshot.period_start.year)
    return f"{name} {bangla_digits(year) if language == 'bn' else year}"


@dataclass(frozen=True)
class Reach:
    warehouse_ids: tuple[uuid.UUID, ...]
    money: bool  # may see values in every one of them


def reach(user: User, organization: Organization) -> Reach:
    """The warehouses whose month `user` may see: snapshots and stock both."""
    found = set(warehouses.warehouses(organization).values_list("pk", flat=True))
    for permission in (SNAPSHOT_VIEW, STOCK_VIEW):
        scope = effective_scope(user, organization, permission)
        found = (found if scope.everything else found & scope.warehouse_ids) if scope.granted else set()
    value = effective_scope(user, organization, VALUE_VIEW)
    money = value.granted and (value.everything or found <= value.warehouse_ids)
    return Reach(tuple(sorted(found)), money)


def lines(snapshot: MonthlySnapshot, warehouse_ids: Collection[uuid.UUID]) -> QuerySet[SnapshotLine, Any]:
    """The lines of those warehouses, per warehouse and item (lots added up)."""
    return (
        SnapshotLine.objects.filter(
            organization_id=snapshot.organization_id, snapshot=snapshot, warehouse_id__in=warehouse_ids
        )
        .values(
            warehouse_key=F("warehouse_id"),
            warehouse_code=F("warehouse__code"),
            warehouse_name_en=F("warehouse__name_en"),
            warehouse_name_bn=F("warehouse__name_bn"),
            item_key=F("item_id"),
            sku=F("item__code"),
            item_name_en=F("item__name_en"),
            item_name_bn=F("item__name_bn"),
            unit_code=F("item__base_uom__code"),
        )
        .annotate(**{f"total_{name}": Sum(name) for name in (*QUANTITIES, *VALUES)})
        .order_by("warehouse_code", "sku", "item_key")
    )


def figures(row: Mapping[str, Any], money: bool) -> dict[str, Any]:
    names = (*QUANTITIES, *VALUES) if money else QUANTITIES
    shown = {k: v for k, v in row.items() if not k.startswith("total_")}
    return {**shown, **{name: row[f"total_{name}"] for name in names}}


def _columns(money: bool) -> list[Column]:
    columns = [
        Column("sku", "Item code", "পণ্যের কোড"),
        Column("item_name", "Item", "পণ্য", bilingual=True),
        Column("unit", "Unit", "একক", source="unit_code"),
        Column("opening_qty", "Opening", "প্রারম্ভিক", QUANTITY),
        Column("in_qty", "In", "জমা", QUANTITY),
        Column("out_qty", "Out", "খরচ", QUANTITY),
        Column("closing_qty", "Closing", "সমাপনী", QUANTITY),
    ]
    if money:
        columns += [
            Column("opening_value", "Opening value", "প্রারম্ভিক মূল্য", MONEY, total=True),
            Column("in_value", "In value", "জমার মূল্য", MONEY, total=True),
            Column("out_value", "Out value", "খরচের মূল্য", MONEY, total=True),
            Column("revaluation_value", "Revaluation", "পুনর্মূল্যায়ন", MONEY, total=True),
            Column("closing_value", "Closing value", "সমাপনী মূল্য", MONEY, total=True),
        ]
    return columns


def _section(title: str, rows: list[dict[str, Any]], columns: list[Column], language: str) -> render.Section:
    totals = [sum((r[c.key] for r in rows), Decimal(0)) if c.total else None for c in columns]
    return render.Section(
        title,
        [[c.value(row, language) for c in columns] for row in rows],
        totals if any(c.total for c in columns) else None,
    )


def document(snapshot: MonthlySnapshot, at: Reach, language: str) -> render.Document:
    organization = organizations.organization_by_id(snapshot.organization_id)
    assert organization is not None
    bn = language == "bn"
    columns = _columns(at.money)
    rows = [figures(row, at.money) for row in lines(snapshot, at.warehouse_ids)]
    by_warehouse: dict[uuid.UUID, list[dict[str, Any]]] = {}
    combined: dict[uuid.UUID, dict[str, Any]] = {}
    for row in rows:
        by_warehouse.setdefault(row["warehouse_key"], []).append(row)
        total = combined.get(row["item_key"])
        if total is None:
            combined[row["item_key"]] = dict(row)
        else:
            for name in (*QUANTITIES, *VALUES) if at.money else QUANTITIES:
                total[name] += row[name]
    sections = [
        _section(
            f"{found[0]['warehouse_code']} · {(bn and found[0]['warehouse_name_bn']) or found[0]['warehouse_name_en']}",
            found,
            columns,
            language,
        )
        for found in by_warehouse.values()
    ]
    if sections:
        everything = sorted(combined.values(), key=lambda r: (r["sku"], str(r["item_key"])))
        sections.append(_section("একত্রিত" if bn else "Consolidated", everything, columns, language))
    codes = list(
        warehouses.warehouses(organization)
        .filter(pk__in=at.warehouse_ids)
        .order_by("code")
        .values_list("code", flat=True)
    )
    listed = ", ".join(codes) if len(codes) <= 12 else (bangla_digits(str(len(codes))) if bn else str(len(codes)))
    taken = timezone.localtime(snapshot.taken_at).strftime("%d-%m-%Y %H:%M")
    return render.Document(
        language=language,
        title=("মাসিক মজুত বিবরণী, " if bn else "Monthly stock statement, ") + month_name(snapshot, language),
        organization=(bn and organization.name_bn) or organization.name_en,
        address=organization.legal_name,
        logo="",
        summary=[
            ("গুদাম" if bn else "Warehouses", listed),
            ("স্ন্যাপশট নেওয়া" if bn else "Taken", bangla_digits(taken) if bn else taken),
        ],
        columns=columns,
        sections=sections,
        totals=None,
        ft_in=frozenset(masterdata.ft_in_unit_codes(organization)),
    )


def content(snapshot: MonthlySnapshot, at: Reach, fmt: str, language: str) -> bytes:
    made = document(snapshot, at, language)
    return render.to_pdf(made) if fmt == "pdf" else render.to_xlsx(made)


def file_name(snapshot: MonthlySnapshot, fmt: str) -> str:
    return f"stock-statement-{snapshot.period_start:%Y-%m}.{fmt}"


def attachments(payload: Mapping[str, Any], user: User, language: str, send: bool = True) -> list[Attached] | None:
    """The files of the announcement e-mail to one person; None: nothing of this month is theirs to see."""
    snapshot = MonthlySnapshot.objects.filter(
        pk=uuid.UUID(str(payload["snapshot_id"])), organization_id=uuid.UUID(str(payload["organization_id"]))
    ).first()
    organization = organizations.organization_by_id(payload["organization_id"])
    if snapshot is None or organization is None:
        return None
    at = reach(user, organization)
    if not at.warehouse_ids:
        return None
    if not send:
        return []
    language = "bn" if language == "bn" else "en"
    # everything that changes what is in the file is in its name
    scope = hashlib.sha256(f"{at.money}|{language}|{','.join(map(str, at.warehouse_ids))}".encode()).hexdigest()[:32]
    made = []
    for fmt, content_type in CONTENT_TYPES.items():
        key = f"{organization.pk}/reports/snapshots/{snapshot.pk}/{scope}.{fmt}"
        try:
            files.storage().open(key).close()
        except FileNotFoundError:
            files.storage().save(key, content(snapshot, at, fmt, language))
        made.append(Attached(file_name(snapshot, fmt), content_type, key))
    return made


def listing(user: User, organization: Organization) -> tuple[Reach, list[tuple[MonthlySnapshot, Decimal | None]]]:
    """The snapshots `user` may open, each with its closing value over their warehouses (None without money)."""
    at = reach(user, organization)
    if not at.warehouse_ids:
        return at, []
    found = []
    for snapshot in MonthlySnapshot.objects.for_org(organization):
        closing = None
        if at.money:
            mine = snapshot.lines.filter(warehouse_id__in=at.warehouse_ids)
            closing = mine.aggregate(total=Sum("closing_value"))["total"] or Decimal(0)
        found.append((snapshot, closing))
    return at, found


def visible(user: User, organization: Organization, pk: uuid.UUID) -> tuple[MonthlySnapshot, Reach]:
    """One snapshot with what of it `user` may see; 404 if none of it."""
    snapshot = MonthlySnapshot.objects.for_org(organization).filter(pk=pk).first()
    at = reach(user, organization)
    if snapshot is None or not at.warehouse_ids:
        raise NotFoundError()
    return snapshot, at
