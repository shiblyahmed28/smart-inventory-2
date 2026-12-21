"""What the dashboard widgets count (8.1). Every function takes the concrete warehouses the caller may see: an empty
collection gives zeros, never everything. A reversed transaction and its reversal are both left out of the flows."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, F, Q, QuerySet, Sum
from django.db.models.functions import TruncDay, TruncMonth
from django.utils import timezone

from apps.masterdata import selectors as masterdata
from core.organizations.models import Organization

from . import selectors
from .models import (
    InventoryBalance,
    InventoryMovement,
    InventoryTransaction,
    ReorderEvent,
    ReorderState,
    StockTransfer,
    TransactionLine,
    TransactionState,
    TransactionType,
    TransferState,
)

ON_THE_ROAD = (TransferState.DISPATCHED, TransferState.PARTIALLY_RECEIVED)
FLOWS = (TransactionType.RECEIPT, TransactionType.ISSUE)


def stock(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], category: uuid.UUID | None
) -> QuerySet[InventoryBalance]:
    """Balance rows that count as stock."""
    rows = selectors.stock_balances(organization, warehouse_ids, {"category": category})
    return rows.filter(status__counts_as_stock=True, on_hand__gt=0)


def items_in_stock(balances: QuerySet[InventoryBalance]) -> int:
    return int(balances.aggregate(n=Count("item_id", distinct=True))["n"])


def value(balances: QuerySet[InventoryBalance]) -> Decimal:
    return selectors.stock_totals(balances, None).value or Decimal(0)


def by_warehouse(balances: QuerySet[InventoryBalance]) -> list[dict[str, Any]]:
    rows = (
        balances.annotate(worth=selectors._worth())
        .values("warehouse_id", "warehouse__code", "warehouse__name_en", "warehouse__name_bn")
        .annotate(items=Count("item_id", distinct=True), value=Sum("worth"))
        .order_by("warehouse__code")
    )
    return [dict(row) for row in rows]


def by_category(balances: QuerySet[InventoryBalance]) -> list[dict[str, Any]]:
    rows = (
        balances.annotate(worth=selectors._worth())
        .values("item__category_id")
        .annotate(items=Count("item_id", distinct=True), value=Sum("worth"))
    )
    return [dict(row) for row in rows]


def with_statuses(balances: QuerySet[InventoryBalance], codes: Collection[str]) -> int:
    """How many items have some stock in one of these statuses."""
    return items_in_stock(balances.filter(status__code__in=codes))


def expiring_lots(balances: QuerySet[InventoryBalance], until: date) -> int:
    """Lots still on the shelf that expire by `until`, the expired ones included."""
    return int(balances.filter(lot__expiry_date__lte=until).aggregate(n=Count("lot_id", distinct=True))["n"])


def _categorised(rows: QuerySet[Any], category: uuid.UUID | None, organization: Organization, prefix: str) -> Any:
    if category is None:
        return rows
    path = masterdata.categories(organization).filter(pk=category).values_list("path", flat=True).first()
    return rows.filter(**{f"{prefix}item__category__path__startswith": path}) if path else rows.none()


def low_stock(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], category: uuid.UUID | None
) -> QuerySet[ReorderEvent]:
    """Standing reorder warnings: what is at or below its reorder point."""
    rows = ReorderEvent.objects.filter(
        organization_id=organization.pk,
        warehouse_id__in=warehouse_ids,
        state__in=(ReorderState.OPEN, ReorderState.ACKNOWLEDGED),
    ).select_related("item__base_uom", "warehouse")
    return _categorised(rows, category, organization, "").order_by("available_at_trigger", "item__code", "pk")


def critical(rows: QuerySet[ReorderEvent]) -> int:
    """Low stock with nothing left to issue."""
    return rows.filter(available_at_trigger__lte=0).count()


def _transfers(organization: Organization, warehouse_ids: Collection[uuid.UUID]) -> QuerySet[StockTransfer]:
    return StockTransfer.objects.for_org(organization).filter(
        Q(source_warehouse_id__in=warehouse_ids) | Q(destination_warehouse_id__in=warehouse_ids)
    )


def transfers_waiting(organization: Organization, warehouse_ids: Collection[uuid.UUID]) -> int:
    """Drafts that wait for approval at their source."""
    rows = StockTransfer.objects.for_org(organization)
    return rows.filter(source_warehouse_id__in=warehouse_ids, state=TransferState.DRAFT).count()


def transfers_in_transit(organization: Organization, warehouse_ids: Collection[uuid.UUID]) -> int:
    return _transfers(organization, warehouse_ids).filter(state__in=ON_THE_ROAD).count()


def _bounds(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """The first moment of the first day and of the day after the last, in the local zone."""
    zone = timezone.get_current_timezone()
    start = datetime.combine(date_from, time.min, tzinfo=zone)
    return start, datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=zone)


def _flows(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], date_from: date, date_to: date
) -> QuerySet[InventoryTransaction]:
    start, end = _bounds(date_from, date_to)
    return InventoryTransaction.objects.for_org(organization).filter(
        warehouse_id__in=warehouse_ids,
        txn_type__in=FLOWS,
        state=TransactionState.POSTED,
        reverses__isnull=True,
        posted_at__gte=start,
        posted_at__lt=end,
    )


def flow_counts(
    organization: Organization,
    warehouse_ids: Collection[uuid.UUID],
    date_from: date,
    date_to: date,
    category: uuid.UUID | None,
) -> dict[str, int]:
    """How many receipts and issues were posted (with a line of the category, when one is given)."""
    rows = _flows(organization, warehouse_ids, date_from, date_to)
    if category is not None:
        rows = rows.filter(pk__in=_categorised(_lines(organization, rows), category, organization, "").values("txn_id"))
    found = dict(rows.values_list("txn_type").annotate(n=Count("pk")).order_by())
    return {kind: int(found.get(kind, 0)) for kind in FLOWS}


def _lines(organization: Organization, flows: QuerySet[InventoryTransaction]) -> Any:
    return TransactionLine.objects.for_org(organization).filter(txn__in=flows)


def trend(
    organization: Organization,
    warehouse_ids: Collection[uuid.UUID],
    date_from: date,
    date_to: date,
    category: uuid.UUID | None,
    *,
    monthly: bool,
) -> list[dict[str, Any]]:
    """Per bucket and flow: the number of lines and their value."""
    flows = _flows(organization, warehouse_ids, date_from, date_to)
    movements = InventoryMovement.objects.for_org(organization).filter(txn__in=flows)
    movements = _categorised(movements, category, organization, "")
    bucket = TruncMonth("txn__posted_at") if monthly else TruncDay("txn__posted_at")
    rows = (
        movements.annotate(bucket=bucket)
        .values("bucket", kind=F("txn__txn_type"))
        .annotate(lines=Count("line_id", distinct=True), value=Sum("value_delta"))
        .order_by("bucket")
    )
    return list(rows)


def issued_items(
    organization: Organization,
    warehouse_ids: Collection[uuid.UUID],
    date_from: date,
    date_to: date,
    category: uuid.UUID | None,
) -> list[dict[str, Any]]:
    """What went out, per item: how often, how much in the base unit and what it was worth."""
    flows = _flows(organization, warehouse_ids, date_from, date_to).filter(txn_type=TransactionType.ISSUE)
    movements = InventoryMovement.objects.for_org(organization).filter(txn__in=flows)
    movements = _categorised(movements, category, organization, "")
    rows = (
        movements.values("item_id", "item__code", "item__name_en", "item__name_bn", "item__base_uom__code")
        .annotate(lines=Count("line_id", distinct=True), qty=Sum("qty_delta"), value=Sum("value_delta"))
        .order_by("item__code")
    )
    return [{**row, "qty": -row["qty"], "value": -row["value"]} for row in rows]


def recent(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], category: uuid.UUID | None, limit: int = 10
) -> list[InventoryTransaction]:
    rows = InventoryTransaction.objects.for_org(organization).filter(
        warehouse_id__in=warehouse_ids, posted_at__isnull=False
    )
    if category is not None:
        rows = rows.filter(pk__in=_categorised(_lines(organization, rows), category, organization, "").values("txn_id"))
    return list(rows.select_related("warehouse", "posted_by").order_by("-posted_at", "-pk")[:limit])
