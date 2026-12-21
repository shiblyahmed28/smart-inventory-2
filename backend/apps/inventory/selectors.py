"""Reads of the inventory app. Every query starts from the organization (invariant 11)."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db import connection
from django.db.models import (
    DecimalField,
    Expression,
    ExpressionWrapper,
    F,
    Model,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from apps.masterdata import selectors as masterdata
from apps.masterdata.models import UOM, Item
from apps.masterdata.services import convert
from apps.warehouses.models import Location
from apps.warehouses.selectors import locations as warehouse_locations
from core.accounts.models import User
from core.common.exceptions import ValidationFailed
from core.files.owners import OwnerRecord
from core.organizations.models import Organization

from .models import (
    AdjustmentReason,
    IdentifierTarget,
    InventoryBalance,
    InventoryIdentifier,
    InventoryLot,
    InventoryMovement,
    InventoryStatus,
    InventoryTransaction,
    InventoryUnit,
    ItemValuation,
    ReorderEvent,
    StockDocument,
    StockDocumentLine,
    StockReservation,
    StockState,
    StockTransfer,
    StockTransferEvent,
    StockTransferLine,
    TransactionLine,
    TransactionState,
    TransactionType,
    TransferEventKind,
)


def statuses(organization: Organization) -> QuerySet[InventoryStatus]:
    return InventoryStatus.objects.for_org(organization)


def status_by_code(organization: Organization, code: str) -> InventoryStatus | None:
    return statuses(organization).filter(code=code).first()


def adjustment_reasons(organization: Organization, *, active_only: bool = True) -> QuerySet[AdjustmentReason]:
    rows = AdjustmentReason.objects.for_org(organization)
    return rows.filter(is_active=True) if active_only else rows


@dataclass(frozen=True)
class LedgerMismatch:
    kind: str  # BALANCE, RESERVED (against the reservations), VALUATION (a pool against its movements) or LAYERS (FIFO)
    organization_id: uuid.UUID
    warehouse_id: uuid.UUID | None
    location_id: uuid.UUID | None
    item_id: uuid.UUID
    lot_id: uuid.UUID | None
    unit_id: uuid.UUID | None
    status_id: uuid.UUID | None
    pool_id: uuid.UUID | None
    grade_id: uuid.UUID | None
    expected: Decimal  # quantity: the movements, the reservations or the layers
    on_hand: Decimal  # quantity: what the row says
    expected_value: Decimal
    value: Decimal


# One statement, so it sees one consistent moment even while postings run.
_MISMATCHES = """
SELECT 'BALANCE', organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id,
       SUM(moved) AS expected, SUM(held) AS on_hand, SUM(moved_value), SUM(held_value)
FROM (
    SELECT organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id,
           qty_delta AS moved, 0 AS held, value_delta AS moved_value, 0 AS held_value
    FROM inventory_inventorymovement
    UNION ALL
    SELECT organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id, 0,
           on_hand, 0, value
    FROM inventory_inventorybalance
) AS ledger
GROUP BY organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id
HAVING SUM(moved) <> SUM(held) OR SUM(moved_value) <> SUM(held_value)
UNION ALL
-- What a balance says is held is what its active reservations still hold.
SELECT 'RESERVED', organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id,
       SUM(wanted), SUM(said), 0, 0
FROM (
    SELECT organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id,
           qty - used AS wanted, 0 AS said
    FROM inventory_stockreservation WHERE state = 'ACTIVE'
    UNION ALL
    SELECT organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id, 0,
           reserved
    FROM inventory_inventorybalance
) AS holds
GROUP BY organization_id, warehouse_id, location_id, item_id, lot_id, unit_id, status_id, pool_id, grade_id
HAVING SUM(wanted) <> SUM(said)
UNION ALL
SELECT 'VALUATION', v.organization_id, v.warehouse_id, NULL, v.item_id, v.lot_id, v.unit_id, NULL, NULL, NULL,
       COALESCE(SUM(m.qty_delta), 0), v.qty, COALESCE(SUM(m.value_delta), 0), v.value
FROM inventory_itemvaluation v LEFT JOIN inventory_inventorymovement m ON m.valuation_id = v.id
GROUP BY v.id
HAVING COALESCE(SUM(m.qty_delta), 0) <> v.qty OR COALESCE(SUM(m.value_delta), 0) <> v.value OR v.value < 0
UNION ALL
-- Layers never hold more than the pool (less is possible: units that came back into a deficit carry no layer), and
-- hold exactly its value.
SELECT 'LAYERS', v.organization_id, v.warehouse_id, NULL, v.item_id, v.lot_id, v.unit_id, NULL, NULL, NULL,
       COALESCE(SUM(l.remaining_qty), 0), v.qty, COALESCE(SUM(l.remaining_value), 0), v.value
FROM inventory_itemvaluation v LEFT JOIN inventory_costlayer l ON l.valuation_id = v.id
WHERE v.method = 'FIFO'
GROUP BY v.id
HAVING COALESCE(SUM(l.remaining_value), 0) <> v.value
    OR COALESCE(SUM(l.remaining_qty), 0) > GREATEST(v.qty, 0)
ORDER BY 1, 2, 3, 4, 5
"""


def ledger_mismatches() -> list[LedgerMismatch]:
    """Every balance, pool and FIFO queue that does not agree with the movements, over all organizations (an
    operator's check)."""
    with connection.cursor() as cursor:
        cursor.execute(_MISMATCHES)
        return [LedgerMismatch(*row) for row in cursor.fetchall()]


def item_valuations(organization: Organization) -> QuerySet[ItemValuation]:
    return ItemValuation.objects.for_org(organization).select_related("item", "warehouse")


def lots(organization: Organization) -> QuerySet[InventoryLot]:
    return InventoryLot.objects.for_org(organization).select_related("item").order_by("item__code", "lot_no", "id")


def units(organization: Organization) -> QuerySet[InventoryUnit]:
    return (
        InventoryUnit.objects.for_org(organization)
        .select_related("item", "lot", "parent_unit", "status", "current_warehouse", "current_location")
        .order_by("oid")
    )


def unit_history(unit: InventoryUnit, warehouse_ids: Collection[uuid.UUID] | None) -> QuerySet[InventoryMovement]:
    """The movements of one unit, oldest first; only those in `warehouse_ids` when given."""
    rows = InventoryMovement.objects.filter(organization_id=unit.organization_id, unit_id=unit.pk)
    if warehouse_ids is not None:
        rows = rows.filter(warehouse_id__in=warehouse_ids)
    return rows.select_related("txn", "warehouse", "location", "status").order_by("posted_at", "id")


def identifiers(organization: Organization) -> QuerySet[InventoryIdentifier]:
    return InventoryIdentifier.objects.for_org(organization).order_by("target_type", "value", "id")


def identifiers_in_warehouses(
    rows: QuerySet[InventoryIdentifier], organization: Organization, warehouse_ids: Collection[uuid.UUID]
) -> QuerySet[InventoryIdentifier]:
    """Items and lots, plus the units and locations of these warehouses."""
    units_there = InventoryUnit.objects.for_org(organization).filter(current_warehouse_id__in=warehouse_ids)
    places = Location.objects.filter(organization=organization, warehouse_id__in=warehouse_ids)
    return rows.filter(
        Q(target_type__in=(IdentifierTarget.ITEM, IdentifierTarget.LOT))
        | Q(target_type=IdentifierTarget.UNIT, target_id__in=units_there.values("pk"))
        | Q(target_type=IdentifierTarget.LOCATION, target_id__in=places.values("pk"))
    )


# ---------------------------------------------------------------- stock enquiry, ledger and bin card (5.5)
# Every function takes `warehouse_ids`: the warehouses the caller's scope reaches, or None for all of them. The filter
# goes on first, so pages and totals are worked out over what the caller may see and nothing else.
_QTY = DecimalField(max_digits=38, decimal_places=6)
_MONEY = DecimalField(max_digits=38, decimal_places=12)


def _scoped[M: Model](rows: QuerySet[M], warehouse_ids: Collection[uuid.UUID] | None) -> QuerySet[M]:
    return rows if warehouse_ids is None else rows.filter(warehouse_id__in=warehouse_ids)


def _under(organization: Organization, location_id: uuid.UUID) -> Q:
    """The location and everything below it. An unknown one matches nothing."""
    path = Location.objects.filter(organization=organization, pk=location_id).values_list("path", flat=True).first()
    return Q(location__path__startswith=path) if path else Q(pk__in=[])


def _worth() -> Expression:
    """What a balance is worth: on hand x the average cost of its pool (D-057). Stock below zero is worth nothing.
    The pool is the most exact one there is: of the unit, of the lot, or of the item."""
    cost = (
        ItemValuation.objects.filter(
            Q(warehouse__isnull=True) | Q(warehouse_id=OuterRef("warehouse_id")),
            Q(lot_id__isnull=True) | Q(lot_id=OuterRef("lot_id")),
            Q(unit_id__isnull=True) | Q(unit_id=OuterRef("unit_id")),
            organization_id=OuterRef("organization_id"),
            item_id=OuterRef("item_id"),
        )
        .order_by(F("unit_id").asc(nulls_last=True), F("lot_id").asc(nulls_last=True))
        .values("avg_cost")[:1]
    )
    on_hand = Greatest(F("on_hand"), Value(Decimal(0)), output_field=_QTY)
    return ExpressionWrapper(on_hand * Coalesce(Subquery(cost), Value(Decimal(0))), output_field=_MONEY)


def stock_balances(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[InventoryBalance]:
    """The balance rows an enquiry is about. `filters`: item, category (with its sub-categories), warehouse, location
    (with everything below it), lot, status (id), status_code, expiry_from / expiry_to (the lot's expiry date),
    search (item code and names), include_zero."""
    rows = _scoped(InventoryBalance.objects.for_org(organization), warehouse_ids)
    if not filters.get("include_zero"):
        rows = rows.filter(~Q(on_hand=0) | ~Q(reserved=0))
    for name, lookup in (
        ("item", "item_id"), ("warehouse", "warehouse_id"), ("lot", "lot_id"), ("status", "status_id"),
        ("status_code", "status__code"), ("pool", "pool_id"), ("grade", "grade_id"),
        ("expiry_from", "lot__expiry_date__gte"), ("expiry_to", "lot__expiry_date__lte"),
    ):  # fmt: skip
        if filters.get(name) is not None:
            rows = rows.filter(**{lookup: filters[name]})
    if filters.get("location") is not None:
        rows = rows.filter(_under(organization, filters["location"]))
    if filters.get("category") is not None:
        path = masterdata.categories(organization).filter(pk=filters["category"]).values_list("path", flat=True).first()
        rows = rows.filter(item__category__path__startswith=path) if path else rows.none()
    if term := str(filters.get("search") or "").strip():
        rows = rows.filter(
            Q(item__code__icontains=term) | Q(item__name_en__icontains=term) | Q(item__name_bn__icontains=term)
        )
    return rows


# response field -> the status state it sums; "reserved" comes on top, from what the reservations hold
_STATE_FIELDS = {
    "unrestricted": StockState.UNRESTRICTED,
    "quality_inspection": StockState.QUALITY_INSPECTION,
    "blocked": StockState.BLOCKED,
    "returns": StockState.RETURNS,
    "in_transfer": StockState.IN_TRANSFER,
}
STOCK_STATES = ("unrestricted", "reserved", "quality_inspection", "blocked", "returns", "in_transfer")


def state_sums() -> dict[str, Any]:
    """The six quantities of a group of balances as `state_<name>` aggregates (CR-102). Reserved stock is taken out of
    its status's state, so the six add up to the on hand that counts as stock."""

    def total(expression: Any, condition: Q) -> Any:
        return Coalesce(Sum(expression, filter=condition), Value(Decimal(0)), output_field=_QTY)

    sums = {
        f"state_{name}": total(F("on_hand") - F("reserved"), Q(status__stock_state=state))
        for name, state in _STATE_FIELDS.items()
    }
    sums["state_reserved"] = total(F("reserved"), Q(status__counts_as_stock=True))
    return sums


def stock_rows(balances: QuerySet[InventoryBalance]) -> QuerySet[InventoryBalance, dict[str, Any]]:
    """One row per warehouse, location, item, lot and status: the units of a serialized item are added up."""
    group = (
        "warehouse_id", "warehouse__code", "location_id", "location__full_code", "item_id", "item__code",
        "item__name_en", "item__name_bn", "item__tracking_mode", "item__base_uom__code",
        "lot_id", "lot__lot_no", "lot__expiry_date",
        "status_id", "status__code", "pool_id", "pool__code", "grade_id", "grade__code",
    )  # fmt: skip
    return (
        balances.annotate(worth=_worth())
        .values(*group)
        .annotate(
            total_on_hand=Sum("on_hand"), total_reserved=Sum("reserved"), total_value=Sum("worth"), **state_sums()
        )
        .order_by(
            "item__code",
            "warehouse__code",
            "location__full_code",
            "lot__lot_no",
            "status__code",
            "pool__code",
            "grade__code",
            "location_id",
            "lot_id",
        )
    )


@dataclass(frozen=True)
class StockTotals:
    on_hand: Decimal
    reserved: Decimal
    value: Decimal | None  # None when some of the stock counted is in a warehouse whose values the caller may not see
    states: Mapping[str, Decimal]  # the six quantities (CR-102)


def stock_totals(
    balances: QuerySet[InventoryBalance],
    value_warehouse_ids: Collection[uuid.UUID] | None,
    *,
    by_status: bool = False,
) -> StockTotals:
    """Sums over every row of the enquiry, not only one page. Quantities are in each item's base unit. Statuses that
    do not count as stock (lost, disposed) are left out unless the enquiry asks for a status (D-061)."""
    if not by_status:
        balances = balances.filter(status__counts_as_stock=True)
    sums = balances.annotate(worth=_worth()).aggregate(
        held=Sum("on_hand"), kept=Sum("reserved"), money=Sum("worth"), **state_sums()
    )
    hidden = value_warehouse_ids is not None and balances.exclude(warehouse_id__in=value_warehouse_ids).exists()
    return StockTotals(
        sums["held"] or Decimal(0),
        sums["kept"] or Decimal(0),
        None if hidden else sums["money"] or Decimal(0),
        {name: sums[f"state_{name}"] for name in STOCK_STATES},
    )


def stock_available(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[InventoryBalance, dict[str, Any]]:
    """What could be issued: on hand less reserved, in statuses that may be issued, per item and warehouse. Only rows
    with something left. A blocked location is refused when the issue is posted."""
    rows = stock_balances(organization, warehouse_ids, filters).filter(status__available_for_issue=True)
    group = (
        "item_id", "item__code", "item__name_en", "item__name_bn", "item__base_uom__code", "warehouse_id",
        "warehouse__code",
    )  # fmt: skip
    return (
        rows.values(*group)
        .annotate(total_on_hand=Sum("on_hand"), total_reserved=Sum("reserved"))
        .filter(total_on_hand__gt=F("total_reserved"))
        .order_by("item__code", "warehouse__code", "item_id")
    )


def _between[M: Model](rows: QuerySet[M], date_from: date | None, date_to: date | None) -> QuerySet[M]:
    """Posted on these days (inclusive), the days of the server's time zone (Asia/Dhaka)."""
    if date_from is not None:
        rows = rows.filter(posted_at__gte=timezone.make_aware(datetime.combine(date_from, time.min)))
    if date_to is not None:
        rows = rows.filter(posted_at__lt=timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min)))
    return rows


def movements(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[InventoryMovement]:
    rows = _scoped(InventoryMovement.objects.filter(organization_id=organization.pk), warehouse_ids)
    for name, lookup in (
        ("item", "item_id"), ("warehouse", "warehouse_id"), ("lot", "lot_id"), ("unit", "unit_id"),
        ("status", "status_id"), ("txn", "txn_id"), ("txn_type", "txn__txn_type"), ("pool", "pool_id"),
        ("grade", "grade_id"),
    ):  # fmt: skip
        if filters.get(name) is not None:
            rows = rows.filter(**{lookup: filters[name]})
    if filters.get("location") is not None:
        rows = rows.filter(_under(organization, filters["location"]))
    rows = _between(rows, filters.get("date_from"), filters.get("date_to"))
    return rows.select_related(
        "txn", "item__base_uom", "warehouse", "location", "status", "pool", "grade", "lot", "unit", "posted_by"
    )


@dataclass(frozen=True)
class BinCard:
    opening: Decimal  # on hand before the first day shown
    closing: Decimal  # on hand after the last day shown
    lines: QuerySet[Any, Any]  # one per transaction, oldest first
    all_movements: QuerySet[InventoryMovement]

    def before(self, line: Mapping[str, Any]) -> Decimal:
        """The balance just before this line."""
        earlier = self.all_movements.filter(
            Q(posted_at__lt=line["posted_at"]) | Q(posted_at=line["posted_at"], txn_id__lt=line["txn_id"])
        )
        return _sum(earlier)


def _sum(rows: QuerySet[InventoryMovement]) -> Decimal:
    return rows.aggregate(total=Sum("qty_delta"))["total"] or Decimal(0)


def bin_card(
    organization: Organization, item_id: uuid.UUID, warehouse_id: uuid.UUID, date_from: date | None,
    date_to: date | None,
) -> BinCard:  # fmt: skip
    """The history of one item in one warehouse (the caller has checked that they may see it). A transaction is one
    line, so a move between two shelves shows as in and out and does not change the balance."""
    every = InventoryMovement.objects.filter(
        organization_id=organization.pk, item_id=item_id, warehouse_id=warehouse_id
    )
    shown = _between(every, date_from, date_to)
    opening = _sum(every.exclude(pk__in=_between(every, date_from, None).values("pk"))) if date_from else Decimal(0)
    zero = Value(Decimal(0), output_field=_QTY)
    lines = (
        shown.values("txn_id", "txn__number", "txn__txn_type", "posted_at")
        .annotate(
            qty_in=Coalesce(Sum("qty_delta", filter=Q(qty_delta__gt=0)), zero),
            qty_out=Coalesce(-Sum("qty_delta", filter=Q(qty_delta__lt=0)), zero),
        )
        .order_by("posted_at", "txn_id")
    )
    return BinCard(opening, opening + _sum(shown), lines, every)


def transactions(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[InventoryTransaction]:
    """A transaction belongs to the warehouse of its header."""
    rows = _scoped(InventoryTransaction.objects.for_org(organization), warehouse_ids)
    for name in ("warehouse", "txn_type", "state", "number", "source_doc_type", "source_doc_id"):
        if filters.get(name) not in (None, ""):
            rows = rows.filter(**{name: filters[name]})
    rows = _between(rows, filters.get("date_from"), filters.get("date_to"))
    return rows.select_related(
        "warehouse", "counterparty__user", "counterparty__employee", "counterparty__org_unit", "posted_by",
        "reverses", "reversed_by",
    )  # fmt: skip


def transaction_lines(txn: InventoryTransaction) -> QuerySet[TransactionLine]:
    return txn.lines.select_related(
        "item",
        "uom",
        "lot",
        "unit",
        "from_location",
        "to_location",
        "from_status",
        "to_status",
        "pool",
        "grade",
        "to_pool",
        "to_grade",
    ).order_by("line_no")


def touched_warehouses(txn: InventoryTransaction) -> set[uuid.UUID]:
    """Every warehouse whose stock the transaction changed (a dispatch changes two)."""
    return set(txn.movements.values_list("warehouse_id", flat=True))


def key_used(organization: Organization, actor: User | None, idempotency_key: str) -> bool:
    """Has this actor already posted something with the key?"""
    rows = InventoryTransaction.objects.for_org(organization)
    return rows.filter(idempotency_key=str(idempotency_key).strip(), posted_by=actor).exists()


def opened_items(
    organization: Organization, warehouse_id: uuid.UUID, item_ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    """Those of the items with an opening in the warehouse that still stands (6.1): a reversed one does not."""
    rows = TransactionLine.objects.for_org(organization).filter(
        txn__warehouse_id=warehouse_id,
        txn__txn_type=TransactionType.OPENING,
        txn__state=TransactionState.POSTED,
        item_id__in=item_ids,
    )
    return set(rows.values_list("item_id", flat=True))


def standing_openings(organization: Organization, transaction_ids: Collection[uuid.UUID]) -> bool:
    """Is any of these transactions an opening that has not been reversed?"""
    rows = InventoryTransaction.objects.for_org(organization).filter(pk__in=transaction_ids)
    return rows.filter(txn_type=TransactionType.OPENING, state=TransactionState.POSTED).exists()


# ---------------------------------------------------------------- stock documents (6.2)
def documents(
    organization: Organization, kind: str, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[StockDocument]:
    rows = _scoped(StockDocument.objects.for_org(organization).filter(kind=kind), warehouse_ids)
    for name in ("warehouse", "state", "number", "counterparty", "supplier"):
        if filters.get(name) not in (None, ""):
            rows = rows.filter(**{name: filters[name]})
    if filters.get("search"):
        term = filters["search"]
        rows = rows.filter(
            Q(number__icontains=term) | Q(reference_no__icontains=term) | Q(purpose__icontains=term)
        )  # fmt: skip
    return rows.select_related("warehouse", "supplier", "counterparty", "transaction", "created_by").order_by("-id")


def document_lines(document: StockDocument) -> QuerySet[StockDocumentLine]:
    return (
        StockDocumentLine.objects.filter(document=document, organization_id=document.organization_id)
        .select_related("item", "uom", "location", "status", "lot", "unit", "pool", "grade", "to_pool", "to_grade")
        .order_by("line_no")
    )


@dataclass
class Waiting:
    """One line of a posted return and what of it still waits for inspection (base unit)."""

    line: StockDocumentLine
    posted: TransactionLine  # the ledger line: its lot, unit, place and status
    key: tuple[object, ...]  # item, lot, unit, place, status, pool, grade
    left: Decimal


def return_waiting(document: StockDocument) -> list[Waiting]:
    """Inspections are not tied to a line, so the same item, lot, unit, place and status share what is left; it is
    given to the lines in their order. A reversed inspection does not count."""
    if document.transaction_id is None:
        return []
    posted = list(TransactionLine.objects.filter(txn_id=document.transaction_id, cascaded=False).order_by("line_no"))
    inspected = TransactionLine.objects.filter(
        organization_id=document.organization_id,
        txn__source_doc_type="inventory.return_inspection",
        txn__source_doc_id=document.pk,
        txn__state=TransactionState.POSTED,
        cascaded=False,
    )
    done: dict[Any, Decimal] = {}
    for row in inspected:
        key = (
            row.item_id,
            row.lot_id,
            row.unit_id,
            row.from_location_id,
            row.from_status_id,
            row.pool_id,
            row.grade_id,
        )
        done[key] = done.get(key, Decimal(0)) + row.base_qty
    rows = []
    for line, ledger in zip(document_lines(document), posted, strict=True):
        key = (
            ledger.item_id, ledger.lot_id, ledger.unit_id, ledger.to_location_id, ledger.to_status_id,
            ledger.pool_id, ledger.grade_id,
        )  # fmt: skip
        used = min(done.get(key, Decimal(0)), ledger.base_qty)
        done[key] = done.get(key, Decimal(0)) - used
        rows.append(Waiting(line, ledger, key, ledger.base_qty - used))
    return rows


def line_available(line: StockDocumentLine) -> Decimal:
    """What the line's location holds and nobody reserved, of that item, status, lot and unit, in the base unit."""
    assert line.location_id is not None and line.status_id is not None
    rows = InventoryBalance.objects.filter(
        organization_id=line.organization_id,
        location_id=line.location_id,
        item_id=line.item_id,
        status_id=line.status_id,
        pool_id=line.pool_id,
        grade_id=line.grade_id,
    )
    if line.lot_id:
        rows = rows.filter(lot_id=line.lot_id)
    if line.unit_id:
        rows = rows.filter(unit_id=line.unit_id)
    found = rows.aggregate(value=Sum(F("on_hand") - F("reserved")))["value"]
    return found if found is not None else Decimal(0)


def document_owner(organization: Organization, pk: uuid.UUID) -> OwnerRecord | None:
    """For attachments: who may reach a document's files is decided by its warehouse."""
    found = StockDocument.objects.for_org(organization).select_related("warehouse").filter(pk=pk).first()
    return OwnerRecord(found, found.warehouse.org_unit_id, found.warehouse_id) if found else None


def in_unit(unit: UOM, quantities: Mapping[uuid.UUID, Decimal], items: Mapping[uuid.UUID, Item]) -> Decimal | None:
    """The quantities of several items added up in one unit; None when none of them converts to it."""
    amounts = []
    for item_id, qty in quantities.items():
        try:
            amounts.append(convert(qty, items[item_id].base_uom, unit, items[item_id]))
        except ValidationFailed:
            continue
    return sum(amounts, Decimal(0)) if amounts else None


def location_usage(organization: Organization, warehouse_id: uuid.UUID) -> list[dict[str, Any]]:
    """What each location with a capacity holds of it: the stock in the location itself, as the posting check counts
    it. `used` is null when unknown: items carry no weight or volume, and a quantity that does not convert to the
    capacity unit cannot be counted."""
    places = list(
        warehouse_locations(organization)
        .filter(warehouse_id=warehouse_id)
        .filter(Q(capacity_qty__isnull=False) | Q(capacity_weight__isnull=False) | Q(capacity_volume__isnull=False))
    )
    held: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = {}
    items: dict[uuid.UUID, Item] = {}
    for row in InventoryBalance.objects.select_related("item__base_uom").filter(
        organization=organization, location__in=places, on_hand__gt=0
    ):
        per_item = held.setdefault(row.location_id, {})
        per_item[row.item_id] = per_item.get(row.item_id, Decimal(0)) + row.on_hand
        items[row.item_id] = row.item
    rows = []
    for place in places:
        stock = held.get(place.pk, {})
        unit = place.capacity_uom
        qty = None
        if place.capacity_qty is not None and unit is not None:
            used = in_unit(unit, stock, items) if stock else Decimal(0)
            qty = {"capacity": place.capacity_qty, "used": used, "uom_code": unit.code}
        unknown = None if stock else Decimal(0)
        rows.append(
            {
                "location": place.pk,
                "qty": qty,
                "weight": (
                    None
                    if place.capacity_weight is None
                    else {"capacity": place.capacity_weight, "used": unknown, "uom_code": "kg"}
                ),
                "volume": (
                    None
                    if place.capacity_volume is None
                    else {"capacity": place.capacity_volume, "used": unknown, "uom_code": "m3"}
                ),
            }
        )
    return rows


def transfers(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[StockTransfer]:
    """A transfer is visible from either end."""
    rows = StockTransfer.objects.for_org(organization)
    if warehouse_ids is not None:
        rows = rows.filter(Q(source_warehouse_id__in=warehouse_ids) | Q(destination_warehouse_id__in=warehouse_ids))
    for name in ("state", "source_warehouse", "destination_warehouse"):
        if filters.get(name) not in (None, ""):
            rows = rows.filter(**{name: filters[name]})
    if filters.get("search"):
        term = filters["search"]
        rows = rows.filter(Q(number__icontains=term) | Q(reference_no__icontains=term))
    return rows.select_related("source_warehouse", "destination_warehouse", "created_by", "approved_by").order_by("-id")


def transfer_lines(transfer: StockTransfer) -> QuerySet[StockTransferLine]:
    return (
        StockTransferLine.objects.filter(transfer=transfer, organization_id=transfer.organization_id)
        .select_related("item", "uom", "from_location", "lot", "unit", "pool", "grade")
        .order_by("line_no")
    )


def transfer_events(transfer: StockTransfer) -> QuerySet[StockTransferEvent]:
    return (
        StockTransferEvent.objects.filter(transfer=transfer, organization_id=transfer.organization_id)
        .select_related("transaction")
        .order_by("id")
    )


def transfer_totals(transfer: StockTransfer) -> dict[uuid.UUID, dict[str, Decimal]]:
    """Per line: what was dispatched, received, returned and written off, by postings that are not reversed."""
    totals: dict[uuid.UUID, dict[str, Decimal]] = {}
    rows = (
        StockTransferEvent.objects.filter(
            transfer=transfer,
            organization_id=transfer.organization_id,
            transaction__state=TransactionState.POSTED,
        )
        .values("line_id", "kind")
        .annotate(total=Sum("qty"))
    )
    for row in rows:
        line = totals.setdefault(row["line_id"], dict.fromkeys(TransferEventKind.values, Decimal(0)))
        line[row["kind"]] = row["total"]
    return totals


def outstanding(totals: Mapping[str, Decimal] | None) -> Decimal:
    """What of a line is still on the road, in the base unit."""
    if not totals:
        return Decimal(0)
    return totals["DISPATCH"] - totals["RECEIVE"] - totals["RETURN"] - totals["WRITE_OFF"]


def in_transit(organization: Organization, warehouse_ids: Collection[uuid.UUID] | None) -> list[dict[str, Any]]:
    """Every transfer line with something still on the road, from or to these warehouses."""
    open_rows = transfers(organization, warehouse_ids, {}).filter(state__in=("DISPATCHED", "PARTIALLY_RECEIVED"))
    found = []
    for transfer in open_rows:
        totals = transfer_totals(transfer)
        for line in transfer_lines(transfer):
            left = outstanding(totals.get(line.pk))
            if left > 0:
                found.append({"transfer": transfer, "line": line, "qty": left})
    return found


def reservations(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[StockReservation]:
    rows = _scoped(StockReservation.objects.for_org(organization), warehouse_ids)
    for name in ("warehouse", "item", "state"):
        if filters.get(name) not in (None, ""):
            rows = rows.filter(**{name: filters[name]})
    return rows.select_related(
        "warehouse", "location", "item__base_uom", "lot", "unit", "status", "pool", "grade"
    ).order_by("-id")


def reorder_events(
    organization: Organization, warehouse_ids: Collection[uuid.UUID] | None, filters: Mapping[str, Any]
) -> QuerySet[ReorderEvent]:
    rows = _scoped(ReorderEvent.objects.filter(organization_id=organization.pk), warehouse_ids)
    for name, lookup in (("state", "state"), ("warehouse", "warehouse_id"), ("item", "item_id")):
        if filters.get(name):
            rows = rows.filter(**{lookup: filters[name]})
    return rows.select_related("item", "item__base_uom", "warehouse", "acknowledged_by").order_by("-created_at", "-id")


def units_with_serial(organization: Organization, serial_no: str) -> QuerySet[InventoryUnit]:
    return units(organization).filter(serial_no=serial_no)


def last_transaction_number(unit: InventoryUnit) -> str:
    """The number of the last posting that moved this unit ("" when nothing has)."""
    movement = unit_history(unit, None).last()
    return str(movement.txn.number) if movement else ""


def reserved_units(organization: Organization, unit_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these units are held for someone where they stand (one query, for a list of hundreds)."""
    rows = InventoryBalance.objects.filter(organization=organization, unit_id__in=unit_ids, reserved__gt=0)
    return {pk for pk in rows.values_list("unit_id", flat=True) if pk is not None}


@dataclass(frozen=True)
class FreeStock:
    """A balance something can be held from, in the item's base unit."""

    location_id: uuid.UUID
    item_id: uuid.UUID
    lot_id: uuid.UUID | None
    unit_id: uuid.UUID | None
    qty: Decimal
    pool_id: uuid.UUID
    grade_id: uuid.UUID


def free_stock(organization: Organization, warehouse_id: uuid.UUID, item_ids: Collection[uuid.UUID]) -> list[FreeStock]:
    """What can be reserved at one warehouse, in the order it should leave: first expiry first, then oldest place.
    Only AVAILABLE stock at pickable places; expired lots are left out."""
    rows = (
        InventoryBalance.objects.for_org(organization)
        .filter(
            warehouse_id=warehouse_id,
            item_id__in=item_ids,
            status__code="AVAILABLE",
            on_hand__gt=F("reserved"),
            location__is_virtual=False,
            location__is_pickable=True,
        )
        .exclude(lot__expiry_date__lt=timezone.localdate())
        .order_by(F("lot__expiry_date").asc(nulls_last=True), "location__code", "id")
    )
    return [
        FreeStock(x.location_id, x.item_id, x.lot_id, x.unit_id, x.on_hand - x.reserved, x.pool_id, x.grade_id)
        for x in rows
    ]
