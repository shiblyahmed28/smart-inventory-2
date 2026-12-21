"""Rows of the reports that read stock (8.3). Every function takes the concrete warehouses the caller may see: an empty
collection gives no rows, never everything. Rows are dicts keyed like the report's columns."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterator, Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import (
    Case,
    DecimalField,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.masterdata import selectors as masterdata
from apps.masterdata.models import PartyType
from apps.warehouses import selectors as warehouse_selectors
from core.organizations.models import Organization

from . import selectors
from .models import (
    InventoryBalance,
    InventoryMovement,
    ReorderEvent,
    ReorderState,
    StatusCode,
    StockTransferLine,
    TransactionState,
    TransactionType,
    TransferEventKind,
    TransferState,
)

_MONEY: DecimalField = DecimalField(max_digits=20, decimal_places=6)
_QTY_FIELD: DecimalField = DecimalField(max_digits=18, decimal_places=6)


def stock_balance(
    organization: Organization,
    warehouse_ids: Collection[uuid.UUID],
    filters: Mapping[str, Any],
    *,
    combined: bool,
) -> QuerySet[InventoryBalance, Any]:
    """Stock that counts as stock, one row per item and warehouse, or per item over all of them (`combined`)."""
    balances = selectors.stock_balances(organization, warehouse_ids, filters).filter(status__counts_as_stock=True)
    group = {
        "item_key": F("item_id"),
        "sku": F("item__code"),
        "item_name_en": F("item__name_en"),
        "item_name_bn": F("item__name_bn"),
        "category_name_en": F("item__category__name_en"),
        "category_name_bn": F("item__category__name_bn"),
        "unit_code": F("item__base_uom__code"),
    }
    order = ["sku", "item_key"]
    if not combined:
        group |= {
            "warehouse_key": F("warehouse_id"),
            "warehouse_code": F("warehouse__code"),
            "warehouse_name_en": F("warehouse__name_en"),
            "warehouse_name_bn": F("warehouse__name_bn"),
        }
        order = ["warehouse_code", "warehouse_key", *order]
    return (
        balances.annotate(worth=selectors._worth())
        .values(**group)
        .annotate(
            on_hand_sum=Sum("on_hand"),
            reserved_sum=Sum("reserved"),
            value=Sum("worth"),
            **selectors.state_sums(),
        )
        .annotate(
            available=F("state_unrestricted"),  # only unrestricted stock can be used (CR-102)
            unit_cost=Case(
                When(on_hand_sum__gt=0, then=ExpressionWrapper(F("value") / F("on_hand_sum"), output_field=_MONEY)),
                default=Value(None),
                output_field=_MONEY,
            ),
        )
        .order_by(*order)
    )


# ---------------------------------------------------------------- the standard pack (8.5)
TYPE_BN = {
    TransactionType.OPENING: "প্রারম্ভিক মজুত",
    TransactionType.RECEIPT: "গ্রহণ",
    TransactionType.ISSUE: "প্রদান",
    TransactionType.TRANSFER_DISPATCH: "স্থানান্তর প্রেরণ",
    TransactionType.TRANSFER_RECEIVE: "স্থানান্তর গ্রহণ",
    TransactionType.RETURN: "ফেরত",
    TransactionType.ADJUSTMENT: "সমন্বয়",
    TransactionType.AUDIT_ADJUSTMENT: "নিরীক্ষা সমন্বয়",
    TransactionType.STATUS_CHANGE: "অবস্থা পরিবর্তন",
    TransactionType.DISPOSAL: "নিষ্পত্তি",
    TransactionType.POOL_MOVE: "পুল বা গ্রেড স্থানান্তর",
    TransactionType.REVERSAL: "বিপরীত লেনদেন",
}
STATE_BN = {
    TransferState.DRAFT: "খসড়া",
    TransferState.APPROVED: "অনুমোদিত",
    TransferState.DISPATCHED: "প্রেরিত",
    TransferState.PARTIALLY_RECEIVED: "আংশিক গৃহীত",
    TransferState.RECEIVED: "গৃহীত",
    TransferState.CLOSED: "গরমিল নিষ্পত্তি করে বন্ধ",
    TransferState.CANCELLED: "বাতিল",
}
RECEIVER_BN = {
    PartyType.USER: "ব্যবহারকারী",
    PartyType.EMPLOYEE: "কর্মী",
    PartyType.DEPARTMENT: "বিভাগ",
    PartyType.OFFICE: "অফিস",
    PartyType.EXTERNAL_PERSON: "বাইরের ব্যক্তি",
    PartyType.CONTRACTOR: "ঠিকাদার",
    PartyType.ORGANIZATION: "প্রতিষ্ঠান",
    PartyType.CUSTOMER: "গ্রাহক / সাইট",
    PartyType.OTHER: "অন্যান্য",
}
OPENING_BALANCE = ("Opening balance", "প্রারম্ভিক স্থিতি")
# named here so that analytics does not import the inventory models (import-linter)
RECEIPT, ISSUE, OPENING = TransactionType.RECEIPT, TransactionType.ISSUE, TransactionType.OPENING
# what brings stock into a warehouse from outside it; a move between shelves or statuses does not make stock younger
ARRIVALS = (
    TransactionType.OPENING,
    TransactionType.RECEIPT,
    TransactionType.RETURN,
    TransactionType.TRANSFER_RECEIVE,
    TransactionType.ADJUSTMENT,
    TransactionType.AUDIT_ADJUSTMENT,
)
AGE_BUCKETS = (("age_30", 30), ("age_90", 90), ("age_180", 180), ("age_older", None))


class Mapped:
    """A queryset whose rows are finished in Python, still paged and counted by the database. `sums` names the
    annotations of the queryset that a column may total."""

    def __init__(self, queryset: Any, finish: Callable[[list[Any]], list[dict[str, Any]]]) -> None:
        self.queryset, self.finish = queryset, finish

    def count(self) -> int:
        return int(self.queryset.count())

    def __getitem__(self, part: slice) -> list[dict[str, Any]]:
        return self.finish(list(self.queryset[part]))

    def __iter__(self) -> Iterator[dict[str, Any]]:
        return iter(self.finish(list(self.queryset)))


def type_names(txn_type: str) -> dict[str, str]:
    return {"type_en": str(TransactionType(txn_type).label), "type_bn": TYPE_BN[TransactionType(txn_type)]}


def _warehouse_fields(prefix: str = "warehouse__") -> dict[str, F]:
    return {
        "warehouse_key": F(f"{prefix}id"),
        "warehouse_code": F(f"{prefix}code"),
        "warehouse_name_en": F(f"{prefix}name_en"),
        "warehouse_name_bn": F(f"{prefix}name_bn"),
    }


def _item_fields(prefix: str = "item__") -> dict[str, F]:
    return {
        "sku": F(f"{prefix}code"),
        "item_name_en": F(f"{prefix}name_en"),
        "item_name_bn": F(f"{prefix}name_bn"),
        "unit_code": F(f"{prefix}base_uom__code"),
    }


def _of_items(organization: Organization, rows: Any, filters: Mapping[str, Any], prefix: str = "item__") -> Any:
    """The category (with its sub-categories), item and item search filters on rows that name an item."""
    if filters.get("item") is not None:
        rows = rows.filter(**{f"{prefix}id": filters["item"]})
    if filters.get("category") is not None:
        path = masterdata.categories(organization).filter(pk=filters["category"]).values_list("path", flat=True).first()
        rows = rows.filter(**{f"{prefix}category__path__startswith": path}) if path else rows.none()
    if term := str(filters.get("search") or "").strip():
        rows = rows.filter(
            Q(**{f"{prefix}code__icontains": term})
            | Q(**{f"{prefix}name_en__icontains": term})
            | Q(**{f"{prefix}name_bn__icontains": term})
        )
    return rows


def _movements(organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]) -> Any:
    rows = selectors.movements(
        organization,
        warehouse_ids,
        {"date_from": filters.get("date_from"), "date_to": filters.get("date_to")},
    ).select_related(None)
    return _of_items(organization, rows, filters)


def _standing(rows: Any) -> Any:
    """Only transactions that stand: a reversed one and its reversal both drop out."""
    return rows.filter(txn__state=TransactionState.POSTED, txn__reverses__isnull=True)


def movement_register(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]
) -> Mapped:
    rows = (
        _movements(organization, warehouse_ids, filters)
        .values(
            "posted_at",
            number=F("txn__number"),
            type_code=F("txn__txn_type"),
            location_code=F("location__full_code"),
            status_en=F("status__name_en"),
            status_bn=F("status__name_bn"),
            qty=F("qty_delta"),
            value=F("value_delta"),
            **_warehouse_fields(),
            **_item_fields(),
        )
        .order_by("posted_at", "pk")
    )
    return Mapped(rows, lambda found: [{**row, **type_names(row["type_code"])} for row in found])


def item_ledger(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """The bin card of one item: per warehouse the balance brought forward, then one line per transaction."""
    item = masterdata.items(organization).filter(pk=filters["item"]).select_related("base_uom").first()
    if item is None:
        return []
    found: list[dict[str, Any]] = []
    warehouses = warehouse_selectors.warehouses(organization).filter(pk__in=warehouse_ids).order_by("code")
    for warehouse in warehouses:
        card = selectors.bin_card(organization, item.pk, warehouse.pk, filters.get("date_from"), filters.get("date_to"))
        lines = list(card.lines)
        if not lines and not card.opening:
            continue
        head = {
            "warehouse_key": warehouse.pk,
            "warehouse_code": warehouse.code,
            "warehouse_name_en": warehouse.name_en,
            "warehouse_name_bn": warehouse.name_bn,
            "sku": item.code,
            "item_name_en": item.name_en,
            "item_name_bn": item.name_bn,
            "unit_code": item.base_uom.code,
        }
        balance = card.opening
        found.append(
            {**head, "posted_at": None, "number": "", "type_en": OPENING_BALANCE[0], "type_bn": OPENING_BALANCE[1],
             "qty_in": None, "qty_out": None, "balance": balance}
        )  # fmt: skip
        for line in lines:
            balance += line["qty_in"] - line["qty_out"]
            found.append(
                {**head, "posted_at": line["posted_at"], "number": line["txn__number"],
                 **type_names(line["txn__txn_type"]), "qty_in": line["qty_in"] or None,
                 "qty_out": line["qty_out"] or None, "balance": balance}
            )  # fmt: skip
    return found


def _receivers(organization: Organization, filters: Mapping[str, Any]) -> Any:
    """The parties of one type and/or of a department: their own unit, or their employee's."""
    parties = masterdata.parties(organization)
    if filters.get("receiver_type"):
        parties = parties.filter(party_type=filters["receiver_type"])
    if name := filters.get("department"):
        own = Q(org_unit__name_en__icontains=name) | Q(org_unit__name_bn__icontains=name)
        theirs = Q(org_unit__isnull=True) & (
            Q(employee__org_unit__name_en__icontains=name) | Q(employee__org_unit__name_bn__icontains=name)
        )
        parties = parties.filter(own | theirs)
    return parties


def document_lines_register(
    organization: Organization,
    warehouse_ids: Collection[uuid.UUID],
    filters: Mapping[str, Any],
    txn_type: str,
) -> Mapped:
    """One row per line of the standing receipts, issues or openings: what the line moved and what it was worth."""
    sign = -1 if txn_type == TransactionType.ISSUE else 1
    rows = (
        _standing(_movements(organization, warehouse_ids, filters))
        .filter(txn__txn_type=txn_type)
        .values(
            "line_id",
            "posted_at",
            number=F("txn__number"),
            supplier=F("txn__document__supplier__name_en"),
            reference=F("txn__document__reference_no"),
            purpose=F("txn__document__purpose"),
            party=F("txn__counterparty_id"),
            **_warehouse_fields(),
            **_item_fields(),
        )
        .annotate(qty=Sum("qty_delta") * sign, value=Sum("value_delta") * sign)
        .order_by("posted_at", "line_id")
    )
    if filters.get("purpose"):
        rows = rows.filter(txn__document__purpose__icontains=filters["purpose"])
    if filters.get("receiver_type") or filters.get("department"):
        rows = rows.filter(txn__counterparty_id__in=_receivers(organization, filters).values("pk"))

    def finish(found: list[Any]) -> list[dict[str, Any]]:
        ids = {row["party"] for row in found if row["party"]}
        parties = {
            p.pk: p for p in masterdata.parties(organization).filter(pk__in=ids).select_related("employee__org_unit")
        }
        shown = []
        for row in found:
            party = parties.get(row["party"])
            unit = None
            if party is not None:
                unit = party.org_unit or (party.employee.org_unit if party.employee else None)
            cost = row["value"] / row["qty"] if row["qty"] else None
            shown.append(
                {
                    **row,
                    "unit_cost": cost,
                    "receiver_en": party.display_name_en if party else "",
                    "receiver_bn": party.display_name_bn if party else "",
                    "receiver_type_en": str(party.get_party_type_display()) if party else "",
                    "receiver_type_bn": RECEIVER_BN[PartyType(party.party_type)] if party else "",
                    "department_en": unit.name_en if unit else "",
                    "department_bn": unit.name_bn if unit else "",
                }
            )
        return shown

    return Mapped(rows, finish)


def transfers_register(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]
) -> Mapped:
    """One row per line of every transfer from or to these warehouses, with what is still on the road."""
    rows = StockTransferLine.objects.for_org(organization).filter(
        Q(transfer__source_warehouse_id__in=warehouse_ids) | Q(transfer__destination_warehouse_id__in=warehouse_ids)
    )
    rows = rows.exclude(transfer__state=TransferState.CANCELLED)
    zone = timezone.get_current_timezone()
    if day := filters.get("date_from"):
        rows = rows.filter(transfer__created_at__gte=datetime.combine(day, time.min, tzinfo=zone))
    if day := filters.get("date_to"):
        rows = rows.filter(transfer__created_at__lt=datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone))
    rows = _of_items(organization, rows, filters)

    def total(kind: str) -> Any:
        return Coalesce(Sum("events__qty", filter=Q(events__kind=kind)), Value(Decimal(0)), output_field=_QTY_FIELD)

    found = (
        rows.values(
            "pk",
            number=F("transfer__number"),
            state=F("transfer__state"),
            source=F("transfer__source_warehouse__code"),
            destination=F("transfer__destination_warehouse__code"),
            line_qty=F("base_qty"),
            **_item_fields(),
        )
        .annotate(
            dispatched=total(TransferEventKind.DISPATCH),
            received=total(TransferEventKind.RECEIVE),
            returned=total(TransferEventKind.RETURN),
            lost=total(TransferEventKind.WRITE_OFF),
        )
        .annotate(in_transit=F("dispatched") - F("received") - F("returned") - F("lost"))
        .order_by("number", "line_no", "pk")
    )

    def finish(page: list[Any]) -> list[dict[str, Any]]:
        return [
            {
                **row,
                "status_en": str(TransferState(row["state"]).label),
                "status_bn": STATE_BN[TransferState(row["state"])],
            }
            for row in page
        ]

    return Mapped(found, finish)


def low_stock(organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]) -> Any:
    rows = ReorderEvent.objects.filter(
        organization_id=organization.pk,
        warehouse_id__in=warehouse_ids,
        state__in=(ReorderState.OPEN, ReorderState.ACKNOWLEDGED),
    )
    rows = _of_items(organization, rows, filters)
    return rows.values(
        available=F("available_at_trigger"),
        point=F("reorder_point"),
        order_qty=F("reorder_qty"),
        since=F("created_at"),
        warning_state=F("state"),
        **_warehouse_fields(),
        **_item_fields(),
    ).order_by("warehouse_code", "available", "sku", "pk")


def _held_balances(organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]) -> Any:
    balances = selectors.stock_balances(organization, warehouse_ids, {})
    return _of_items(organization, balances.filter(on_hand__gt=0), filters)


def near_expiry(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any], until: date
) -> Mapped:
    """Lots on the shelf that expire by `until`, the expired ones included."""
    rows = (
        _held_balances(organization, warehouse_ids, filters)
        .filter(lot__expiry_date__lte=until)
        .values(
            location_code=F("location__full_code"),
            lot_number=F("lot__lot_no"),
            expires=F("lot__expiry_date"),
            status_code=F("status__code"),
            status_en=F("status__name_en"),
            status_bn=F("status__name_bn"),
            **_warehouse_fields(),
            **_item_fields(),
        )
        .annotate(qty=Sum("on_hand"))
        .order_by("expires", "warehouse_code", "sku", "location_code", "lot_number", "status_code")
    )
    today = timezone.localdate()
    return Mapped(rows, lambda found: [{**row, "days_left": (row["expires"] - today).days} for row in found])


def held_stock(organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]) -> Any:
    """Damaged, quarantined, lost and the like: on the books but not to be issued."""
    return (
        _held_balances(organization, warehouse_ids, filters)
        .filter(status__available_for_issue=False)
        .exclude(status__code=StatusCode.IN_TRANSIT)  # on the road is not held back: see the transfers report
        .annotate(worth=selectors._worth())
        .values(
            status_code=F("status__code"),
            status_en=F("status__name_en"),
            status_bn=F("status__name_bn"),
            location_code=F("location__full_code"),
            **_warehouse_fields(),
            **_item_fields(),
        )
        .annotate(qty=Sum("on_hand"), value=Sum("worth"))
        .order_by("warehouse_code", "status_code", "sku", "location_code")
    )


def slow_moving(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any], idle_days: int
) -> Mapped:
    """Stock of an item in a warehouse that has not been issued from there for `idle_days`, or never. Stock that
    first arrived within those days is not slow yet."""
    last_issue = _standing(
        InventoryMovement.objects.filter(
            organization_id=organization.pk,
            txn__txn_type=TransactionType.ISSUE,
            item_id=OuterRef("item_id"),
            warehouse_id=OuterRef("warehouse_id"),
        )
    ).order_by("-posted_at")
    arrived = _standing(
        InventoryMovement.objects.filter(
            organization_id=organization.pk,
            txn__txn_type__in=ARRIVALS,
            qty_delta__gt=0,
            item_id=OuterRef("item_id"),
            warehouse_id=OuterRef("warehouse_id"),
        )
    ).order_by("posted_at")
    since = timezone.localdate() - timedelta(days=idle_days)
    edge = datetime.combine(since + timedelta(days=1), time.min, tzinfo=timezone.get_current_timezone())
    rows = (
        _held_balances(organization, warehouse_ids, filters)
        .filter(status__counts_as_stock=True)
        .annotate(worth=selectors._worth())
        .values(**_warehouse_fields(), **_item_fields(), item_key=F("item_id"))
        .annotate(
            qty=Sum("on_hand"),
            value=Sum("worth"),
            last_issue=Subquery(last_issue.values("posted_at")[:1]),
            first_arrival=Subquery(arrived.values("posted_at")[:1]),
        )
        .filter(Q(last_issue__isnull=True) | Q(last_issue__lt=edge), first_arrival__lt=edge)
        .order_by("warehouse_code", F("last_issue").asc(nulls_first=True), "sku", "item_key")
    )
    today = timezone.localdate()

    def finish(found: list[Any]) -> list[dict[str, Any]]:
        return [
            {
                **row,
                "idle_days": (today - timezone.localtime(row["last_issue"]).date()).days if row["last_issue"] else None,
            }
            for row in found
        ]

    return Mapped(rows, finish)


def stock_ageing(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """How long what is on hand has been there, assuming the oldest stock leaves first: the newest arrivals are
    counted back until they cover the quantity on hand; anything they do not explain is in the oldest bucket."""
    rows = list(
        _held_balances(organization, warehouse_ids, filters)
        .filter(status__counts_as_stock=True)
        .values(**_warehouse_fields(), **_item_fields(), item_key=F("item_id"))
        .annotate(qty=Sum("on_hand"))
        .order_by("warehouse_code", "sku", "item_key")
    )
    if not rows:
        return []
    arrivals = (
        _standing(InventoryMovement.objects.filter(organization_id=organization.pk, warehouse_id__in=warehouse_ids))
        .filter(txn__txn_type__in=ARRIVALS, qty_delta__gt=0, item_id__in={row["item_key"] for row in rows})
        .values("warehouse_id", "item_id", "posted_at")
        .annotate(qty=Sum("qty_delta"))
        .order_by("-posted_at")
    )
    history: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[datetime, Decimal]]] = {}
    for arrival in arrivals.iterator():
        history.setdefault((arrival["warehouse_id"], arrival["item_id"]), []).append(
            (arrival["posted_at"], arrival["qty"])
        )
    today = timezone.localdate()
    for row in rows:
        buckets = {key: Decimal(0) for key, _ in AGE_BUCKETS}
        left = row["qty"]
        for posted_at, qty in history.get((row["warehouse_key"], row["item_key"]), []):
            if left <= 0:
                break
            age = (today - timezone.localtime(posted_at).date()).days
            key = next(k for k, edge in AGE_BUCKETS if edge is None or age <= edge)
            taken = min(left, qty)
            buckets[key] += taken
            left -= taken
        buckets["age_older"] += max(left, Decimal(0))
        row.update(buckets)
    return rows


# ---------------------------------------------------------------- month-end snapshots (8.6)
# the grain of a statement line and of the place it lies in: (warehouse, item, lot) and (…, location)
LineKey = tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]
_NIL = Decimal(0)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"))


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=timezone.get_current_timezone())


def _held_at(organization: Organization, before: datetime) -> tuple[dict[Any, Decimal], dict[Any, Decimal]]:
    """What the ledger says stood at that moment: quantity per (warehouse, location, item, lot, valuation pool), and
    the average cost of every pool then."""
    rows = InventoryMovement.objects.filter(organization_id=organization.pk, posted_at__lt=before).order_by()
    pools = {
        row["valuation_id"]: (row["qty"], row["value"])
        for row in rows.values("valuation_id").annotate(qty=Sum("qty_delta"), value=Sum("value_delta"))
    }
    costs = {pool: (value / qty if qty > 0 else _NIL) for pool, (qty, value) in pools.items()}
    held = {
        (r["warehouse_id"], r["location_id"], r["item_id"], r["lot_id"], r["valuation_id"]): r["qty"]
        for r in rows.values("warehouse_id", "location_id", "item_id", "lot_id", "valuation_id").annotate(
            qty=Sum("qty_delta")
        )
    }
    return held, costs


def period_ledger(
    organization: Organization, first: date, last: date
) -> tuple[dict[LineKey, dict[str, Decimal]], dict[tuple[LineKey, uuid.UUID], Decimal]]:
    """Opening, in, out and closing of every (warehouse, item, lot) over the days `first`..`last`, and where the
    closing quantity lay. A transaction counts by what it changed for the line as a whole, so a move between two
    shelves is neither in nor out. `revaluation_value` is what averaging moved besides: opening + in - out +
    revaluation = closing."""
    start, end = _day_start(first), _day_start(last + timedelta(days=1))
    lines: dict[LineKey, dict[str, Decimal]] = {}
    places: dict[tuple[LineKey, uuid.UUID], Decimal] = {}

    def line(key: LineKey) -> dict[str, Decimal]:
        return lines.setdefault(
            key,
            dict.fromkeys(
                (
                    "opening_qty",
                    "in_qty",
                    "out_qty",
                    "closing_qty",
                    "opening_value",
                    "in_value",
                    "out_value",
                    "closing_value",
                ),
                _NIL,
            ),
        )

    for moment, name in ((start, "opening"), (end, "closing")):
        held, costs = _held_at(organization, moment)
        for (warehouse, location, item, lot, pool), qty in held.items():
            if not qty:
                continue
            found = line((warehouse, item, lot))
            found[f"{name}_qty"] += qty
            found[f"{name}_value"] += _cents(max(qty, _NIL) * costs.get(pool, _NIL))
            if name == "closing":
                spot = ((warehouse, item, lot), location)
                places[spot] = places.get(spot, _NIL) + qty
    changes = (
        InventoryMovement.objects.filter(organization_id=organization.pk, posted_at__gte=start, posted_at__lt=end)
        .order_by()
        .values("txn_id", "warehouse_id", "item_id", "lot_id")
        .annotate(qty=Sum("qty_delta"), value=Sum("value_delta"))
    )
    for change in changes.iterator():
        found = line((change["warehouse_id"], change["item_id"], change["lot_id"]))
        qty, value = change["qty"], change["value"]
        if qty > 0 or (not qty and value > 0):
            found["in_qty"] += qty
            found["in_value"] += value
        else:
            found["out_qty"] -= qty
            found["out_value"] -= value
    for found in lines.values():
        found["revaluation_value"] = found["closing_value"] - (
            found["opening_value"] + found["in_value"] - found["out_value"]
        )
    return lines, {spot: qty for spot, qty in places.items() if qty}


def reserved_by_line(organization: Organization) -> dict[LineKey, Decimal]:
    """What is reserved now, per statement line."""
    rows = (
        InventoryBalance.objects.for_org(organization)
        .filter(reserved__gt=0)
        .order_by()
        .values("warehouse_id", "item_id", "lot_id")
        .annotate(qty=Sum("reserved"))
    )
    return {(r["warehouse_id"], r["item_id"], r["lot_id"]): r["qty"] for r in rows}
