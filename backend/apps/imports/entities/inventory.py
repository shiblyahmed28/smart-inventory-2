"""Opening stock from a sheet (6.1, D-063): one row is one line of an opening, and the file posts one document per
warehouse through the same service as the screen.

A row is checked by posting it alone and rolling that back, so it meets exactly the rules of a real posting. The rows
that pass are posted together at the end of the run (`finish`)."""

# ruff: noqa: E501  (column table)
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

from django.db import transaction

from apps.inventory import selectors as inventory_selectors
from apps.inventory.services.documents import opening
from apps.masterdata import selectors as masterdata_selectors
from apps.masterdata.models import Item
from apps.warehouses import selectors as warehouse_selectors
from apps.warehouses.models import Warehouse
from core.accounts.models import User
from core.common.exceptions import ApiError, UnprocessableError
from core.organizations.models import Organization

from ..models import ImportEntity
from .base import BatchResult, CellError, Column, Context, Entity
from .masterdata import load_units


class OpeningStockEntity(Entity):
    key = ImportEntity.OPENING_STOCK
    label_en, label_bn = "Opening stock", "প্রারম্ভিক মজুত"
    import_permissions = (opening.PERMISSION,)
    export_permission = opening.PERMISSION
    allows_activation = False
    batch = True
    can_export = False  # stock is a ledger, not a list to edit and send back

    def columns(self, organization: Organization) -> list[Column]:
        return [
            Column("warehouse", "Warehouse", "গুদাম", "ref", required=True, ref="warehouse", example="WH-A", list_name="warehouse"),
            Column("location", "Location (full code)", "অবস্থান (পূর্ণ কোড)", "code", required=True, example="A-01-R2"),
            Column("sku", "SKU", "SKU", "code", required=True, example="STA-000001"),
            Column("qty", "Quantity", "পরিমাণ", "decimal", required=True, example="25"),
            Column("uom", "Unit", "একক", "ref", ref="uom", example="PCS", list_name="uom", help_en="Empty: the item's base unit", help_bn="ফাঁকা হলে পণ্যের মূল একক"),
            Column("unit_cost", "Unit cost", "একক দর", "decimal", example="12.50", help_en="Needed when the item has no standard cost", help_bn="পণ্যের আদর্শ দর না থাকলে আবশ্যক"),
            Column("lot_no", "Lot number", "লট নম্বর", example="L-2026-01", help_en="For items kept in lots", help_bn="লটে রাখা পণ্যের জন্য"),
            Column("mfg_date", "Made on", "তৈরির তারিখ", "date", example="2026-01-15"),
            Column("expiry_date", "Expires on", "মেয়াদ শেষ", "date", example="2028-01-14"),
            Column("serial_no", "Serial number", "সিরিয়াল নম্বর", example="SN-0001", help_en="For serialized items; quantity 1", help_bn="সিরিয়ালযুক্ত পণ্যের জন্য; পরিমাণ ১"),
            Column("remarks", "Remarks", "মন্তব্য"),
        ]  # fmt: skip

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {
            "warehouse": list(Warehouse.objects.for_org(organization).values_list("code", flat=True)),
            "uom": list(masterdata_selectors.uoms(organization).filter(is_active=True).values_list("code", flat=True)),
        }

    def begin(self, organization: Organization) -> Context:
        ctx = Context(organization)
        ctx.load("warehouse", Warehouse.objects.for_org(organization).values_list("code", "pk"))
        load_units(ctx)
        places = warehouse_selectors.locations(organization).values_list("warehouse_id", "full_code", "pk")
        ctx.extra["locations"] = {(warehouse, code): pk for warehouse, code, pk in places}
        ctx.extra["pending"] = {}  # warehouse → [(row number, line)]
        return ctx

    def prepare(self, ctx: Context, rows: list[dict[str, str]]) -> None:
        codes = {(row.get("sku") or "").strip() for row in rows}
        ctx.load("item", Item.objects.filter(organization=ctx.organization, code__in=codes).values_list("code", "pk"))

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        parts = ("warehouse", "location", "sku", "lot_no", "serial_no")
        return tuple(values.get(part, "") for part in parts)

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        return None  # every row adds stock

    def _line(self, ctx: Context, values: dict[str, str]) -> tuple[uuid.UUID, opening.OpeningLine]:
        warehouse = ctx.find("warehouse", values["warehouse"], "warehouse")
        location = ctx.extra["locations"].get((warehouse, values["location"]))
        if location is None:
            code = values["location"]
            raise CellError("location", "not_found", f"{code} was not found.", f"{code} পাওয়া যায়নি।")
        day = lambda name: date.fromisoformat(values[name]) if values.get(name) else None  # noqa: E731
        return warehouse, opening.OpeningLine(
            item_id=ctx.find("item", values["sku"], "sku"),
            location_id=location,
            qty=Decimal(values["qty"]),
            uom_id=ctx.find("uom", values["uom"], "uom") if values.get("uom") else None,
            unit_cost=Decimal(values["unit_cost"]) if values.get("unit_cost") else None,
            lot_no=values.get("lot_no", ""),
            mfg_date=day("mfg_date"),
            expiry_date=day("expiry_date"),
            serial_no=values.get("serial_no", ""),
            remarks=values.get("remarks", ""),
        )

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Any:
        warehouse, line = self._line(ctx, values)
        with transaction.atomic():
            opening.post_opening(actor, ctx.organization, warehouse, (line,), str(uuid.uuid4()))
            transaction.set_rollback(True)  # only the check: the file posts its rows together
        ctx.extra["pending"].setdefault(warehouse, []).append((ctx.extra["row_number"], line))
        return None

    def finish(self, ctx: Context, actor: User, job_key: uuid.UUID) -> Iterable[BatchResult]:
        for warehouse, pending in sorted(ctx.extra["pending"].items()):
            numbers = [number for number, _ in pending]
            key = f"imp-{job_key.hex}-{warehouse.hex[-20:]}"
            try:
                result = opening.post_opening(actor, ctx.organization, warehouse, [x for _, x in pending], key)
            except ApiError as error:
                yield numbers, None, error
            else:
                yield numbers, result.transaction.pk, None

    def check_commit(self, organization: Organization, earlier_records: Iterable[uuid.UUID]) -> None:
        """The same file twice would add its stock twice."""
        if inventory_selectors.standing_openings(organization, list(earlier_records)):
            raise UnprocessableError(
                "This file has already been posted. Reverse that opening first to post it again.",
                message_bn="এই ফাইলটি আগেই পোস্ট করা হয়েছে। আবার পোস্ট করতে আগে সেই প্রারম্ভিক মজুত রিভার্স করুন।",
                code="already_imported",
            )


ENTITIES: dict[str, Entity] = {e.key: e for e in (OpeningStockEntity(),)}
