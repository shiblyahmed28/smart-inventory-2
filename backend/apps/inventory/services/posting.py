"""The one posting path (AGENTS.md invariant 7, D-005, D-006, D-056).

`post_transaction()` and `reverse_transaction()` are the only code that writes `InventoryMovement` and
`InventoryBalance`. One posting is one database transaction and takes its locks in one fixed order:

1. the idempotency key (advisory lock), so two requests with one key run one after the other; then the organization
   (share: the valuation method holds still) and the named units with everything inside them;
2. the warehouses, then the locations and their ancestors (share locks: nothing is blocked or deactivated under us);
3. the items on their first ever movement (`has_movements`);
4. the balance rows in the order (warehouse, location, item, lot, unit, status, pool, grade), created first when
   missing;
5. the number series, last, because it serializes all postings of one type until commit.

Any failure writes nothing. A deadlock or serialization error is retried once.

**Not checked here:** the caller's permission and warehouse scope. The document that asks for the posting (6.x, the
reverse API of 5.5) checks them with `effective_scope()`; this service guarantees what they rely on: everything named
belongs to the organization, and every location is in the request's warehouse (a transfer dispatch may name another
warehouse as destination).

# Money comes from `services/valuation.py` (the organization's method), inside the same transaction.
# Lots and serialized units (their rules, their official place) are in `services/tracking.py`.
# A line that names a reservation consumes it; `change_reserved` is how reservations.py holds and gives back.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import OperationalError, connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.masterdata import services as masterdata
from apps.masterdata.models import UOM, Item, Tracking
from apps.warehouses import selectors as warehouse_selectors
from apps.warehouses import services as warehouse_services
from apps.warehouses.models import Location, Warehouse
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import (
    IdempotencyConflict,
    InvalidState,
    NotFoundError,
    UnprocessableError,
    ValidationFailed,
)
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_selectors
from core.settings_registry import services as settings_services

from .. import selectors
from ..models import (
    AdjustmentReason,
    InventoryBalance,
    InventoryMovement,
    InventoryStatus,
    InventoryTransaction,
    ItemPool,
    ReasonDirection,
    ReservationState,
    StockGrade,
    StockPool,
    StockReservation,
    TransactionLine,
    TransactionState,
    TransactionType,
)
from . import tracking
from .defaults import default_dimension_ids
from .valuation import Valuation, money

ALLOW_NEGATIVE_SETTING = "inventory.allow_negative_stock"
ZERO = Decimal(0)
QUANTITY_STEP = Decimal("0.000001")
QUANTITY_LIMIT = Decimal(10) ** 12  # NUMERIC(18,6)
COST_LIMIT = Decimal(10) ** 14  # NUMERIC(20, 6)
RETRY_SQLSTATES = {"40001", "40P01"}  # serialization failure, deadlock

# Which sides a line of each type has: "in" (to only), "out" (from only), "both", "one" (exactly one of them).
SHAPES: dict[str, str] = {
    TransactionType.OPENING: "in",
    TransactionType.RECEIPT: "in",
    TransactionType.RETURN: "in",
    TransactionType.ISSUE: "out",
    TransactionType.DISPOSAL: "out",
    TransactionType.TRANSFER_DISPATCH: "both",
    TransactionType.TRANSFER_RECEIVE: "both",
    TransactionType.STATUS_CHANGE: "both",
    TransactionType.POOL_MOVE: "both",
    TransactionType.ADJUSTMENT: "one",
    TransactionType.AUDIT_ADJUSTMENT: "one",
}
NUMBER_PREFIXES: dict[str, str] = {
    TransactionType.OPENING: "OPN",
    TransactionType.RECEIPT: "RCV",
    TransactionType.ISSUE: "ISS",
    TransactionType.TRANSFER_DISPATCH: "TRD",
    TransactionType.TRANSFER_RECEIVE: "TRR",
    TransactionType.RETURN: "RET",
    TransactionType.ADJUSTMENT: "ADJ",
    TransactionType.AUDIT_ADJUSTMENT: "AAD",
    TransactionType.STATUS_CHANGE: "STC",
    TransactionType.DISPOSAL: "DSP",
    TransactionType.POOL_MOVE: "PMV",
    TransactionType.REVERSAL: "REV",
}
REASON_REQUIRED = {TransactionType.ADJUSTMENT, TransactionType.DISPOSAL}


# a placeholder until the line's pool and grade are resolved
NOT_RESOLVED = uuid.UUID(int=0)


@dataclass(frozen=True)
class Identification:
    """How a person entered a line: given by the forms, absent for what the system moves by itself."""

    method: str = "MANUAL"
    values: tuple[str, ...] = ()


@dataclass(frozen=True)
class PostingLine:
    """One thing that moves. `qty` is in `uom_id`; the ledger stores it converted to the item's base unit."""

    item_id: uuid.UUID
    qty: Decimal
    uom_id: uuid.UUID
    from_location_id: uuid.UUID | None = None
    to_location_id: uuid.UUID | None = None
    from_status_id: uuid.UUID | None = None
    to_status_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    unit_cost: Decimal | None = None
    remarks: str = ""
    serial_no: str = ""  # of a unit this line creates
    cascaded: bool = False  # set by the service: a unit moved along with the one it is inside
    reservation_id: uuid.UUID | None = None  # an outgoing line: the reservation this quantity was held by
    identification: Identification | None = None
    # CR-101. None: the organization's default, or for a serialized unit the one it is held in
    pool_id: uuid.UUID | None = None
    grade_id: uuid.UUID | None = None
    # a pool move only: where it goes. None: the same
    to_pool_id: uuid.UUID | None = None
    to_grade_id: uuid.UUID | None = None


@dataclass(frozen=True)
class PostingRequest:
    organization: Organization
    txn_type: str
    warehouse_id: uuid.UUID
    lines: Sequence[PostingLine]
    counterparty_id: uuid.UUID | None = None
    reason_code: str = ""
    remarks: str = ""
    source_doc_type: str = ""
    source_doc_id: uuid.UUID | None = None


@dataclass(frozen=True)
class PostingResult:
    transaction: InventoryTransaction
    replayed: bool = False  # the key had already posted this request: nothing was written now
    warnings: tuple[str, ...] = ()  # "capacity_exceeded:<location code>", "negative_stock"


@dataclass(frozen=True)
class Side:
    """One balance a line changes, and by how much."""

    location: Location
    status: InventoryStatus
    pool_id: uuid.UUID
    grade_id: uuid.UUID
    change: Decimal


@dataclass(frozen=True)
class _Line:
    """A checked line: everything looked up, quantity in the base unit."""

    item: Item
    qty: Decimal
    uom: UOM
    base_qty: Decimal
    source: Location | None
    target: Location | None
    from_status: InventoryStatus | None
    to_status: InventoryStatus | None
    lot_id: uuid.UUID | None
    unit_id: uuid.UUID | None
    unit_cost: Decimal | None
    remarks: str
    serial_no: str = ""
    cascaded: bool = False
    reservation_id: uuid.UUID | None = None
    # always set once resolved; `to_*` equal them unless the line is a pool move
    pool_id: uuid.UUID = NOT_RESOLVED
    grade_id: uuid.UUID = NOT_RESOLVED
    to_pool_id: uuid.UUID = NOT_RESOLVED
    to_grade_id: uuid.UUID = NOT_RESOLVED

    def sides(self) -> list[Side]:
        sides = []
        if self.source is not None and self.from_status is not None:
            sides.append(Side(self.source, self.from_status, self.pool_id, self.grade_id, -self.base_qty))
        if self.target is not None and self.to_status is not None:
            sides.append(Side(self.target, self.to_status, self.to_pool_id, self.to_grade_id, self.base_qty))
        return sides

    @property
    def rebuckets(self) -> bool:
        """It changes pool or grade."""
        return (self.pool_id, self.grade_id) != (self.to_pool_id, self.to_grade_id)

    @property
    def arrives(self) -> bool:
        """Stock reaches a location it was not already in."""
        return self.target is not None and (self.source is None or self.source.pk != self.target.pk)


# (warehouse, location, item, lot, unit, status, pool, grade): the key of a balance, and the order of the locks
type Key = tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID | None, uuid.UUID | None, uuid.UUID, uuid.UUID, uuid.UUID]


def _order(key: Key) -> tuple[tuple[bool, str], ...]:
    return tuple((part is not None, str(part or "")) for part in key)  # nulls first, as the query orders them


def _key(line: _Line, side: Side) -> Key:
    return (
        side.location.warehouse_id, side.location.pk, line.item.pk, line.lot_id, line.unit_id, side.status.pk,
        side.pool_id, side.grade_id,
    )  # fmt: skip


def key_of(row: InventoryBalance | StockReservation) -> Key:
    """The balance a row is, or holds."""
    return (
        row.warehouse_id, row.location_id, row.item_id, row.lot_id, row.unit_id, row.status_id, row.pool_id,
        row.grade_id,
    )  # fmt: skip


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _refused(code: str, en: str, bn: str, field: str = "lines") -> UnprocessableError:
    return UnprocessableError(en, message_bn=bn, code=code, details=[{"field": field, "code": code, "message": en}])


def _retrying[T](work: Callable[[], T]) -> T:
    """Run `work` in its own transaction (a savepoint inside a caller's one); once more after a deadlock."""
    try:
        with transaction.atomic():
            return work()
    except OperationalError as error:
        if getattr(error.__cause__, "sqlstate", None) not in RETRY_SQLSTATES:
            raise
    with transaction.atomic():
        return work()


# ---------------------------------------------------------------- idempotency
def _claim_key(organization: Organization, actor: User | None, key: str) -> InventoryTransaction | None:
    """Wait for anyone posting with the same key, then return what that key already posted."""
    owner = str(actor.pk) if actor else "system"
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"post:{organization.pk}:{owner}:{key}"]
        )
    return (
        InventoryTransaction.objects.for_org(organization).filter(idempotency_key=key, posted_by=actor).first()
    )  # fmt: skip


def _same_request(stored: InventoryTransaction, request: PostingRequest) -> bool:
    header = (
        stored.txn_type, stored.warehouse_id, stored.counterparty_id, stored.reason_code, stored.remarks,
        stored.source_doc_type, stored.source_doc_id,
    )  # fmt: skip
    wanted = (
        request.txn_type, request.warehouse_id, request.counterparty_id, request.reason_code, request.remarks,
        request.source_doc_type, request.source_doc_id,
    )  # fmt: skip
    written = list(stored.lines.filter(cascaded=False).select_related("unit").order_by("line_no"))
    if header != wanted or len(written) != len(request.lines):
        return False
    for was, asked in zip(written, request.lines, strict=True):
        unit_id, lot_id = asked.unit_id, asked.lot_id
        if was.unit is not None:  # what the service filled in itself does not make it another request
            lot_id = lot_id or was.lot_id
            if unit_id is None and was.from_location_id is None:  # the unit that request created
                if asked.serial_no.strip() != was.unit.serial_no:
                    return False
                unit_id = was.unit_id
        pool_id, grade_id = asked.pool_id or was.pool_id, asked.grade_id or was.grade_id
        if (
            was.item_id, was.qty, was.uom_id, was.from_location_id, was.to_location_id, was.from_status_id,
            was.to_status_id, was.lot_id, was.unit_id, was.unit_cost, was.remarks,
            was.pool_id, was.grade_id, was.to_pool_id or was.pool_id, was.to_grade_id or was.grade_id,
        ) != (
            asked.item_id, asked.qty, asked.uom_id, asked.from_location_id, asked.to_location_id,
            asked.from_status_id, asked.to_status_id, lot_id, unit_id, asked.unit_cost, asked.remarks,
            pool_id, grade_id, asked.to_pool_id or pool_id, asked.to_grade_id or grade_id,
        ):  # fmt: skip
            return False
    return True


def _valuation_method(organization: Organization) -> str:
    """The method, under a share lock: it cannot be changed while this posting runs."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT valuation_method FROM organizations_organization WHERE id = %s FOR SHARE", [organization.pk]
        )
        return str(cursor.fetchone()[0])


# ---------------------------------------------------------------- pools and grades (CR-101)
class _Dimensions:
    """The pools and grades of one posting: fills what a line leaves out and checks what it names."""

    def __init__(self, request: PostingRequest) -> None:
        organization = request.organization
        self.default_pool, self.default_grade = default_dimension_ids(organization)
        self.pools = {x.pk: x for x in StockPool.objects.for_org(organization)}
        self.grades = {x.pk: x for x in StockGrade.objects.for_org(organization)}
        self.allowed: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for item_id, pool_id in (
            ItemPool.objects.for_org(organization)
            .filter(item_id__in={x.item_id for x in request.lines})
            .values_list("item_id", "pool_id")
        ):
            self.allowed[item_id].add(pool_id)
        # a unit that leaves without naming them leaves the pool and grade it is in
        wanted = {
            x.unit_id
            for x in request.lines
            if x.unit_id and x.from_location_id and (x.pool_id is None or x.grade_id is None)
        }
        self.held = {
            row.unit_id: (row.pool_id, row.grade_id)
            for row in InventoryBalance.objects.for_org(organization).filter(unit_id__in=wanted, on_hand__gt=0)
        }

    def of(self, line: PostingLine) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
        """(pool, grade, to pool, to grade) of a line, each the organization's own: else 404."""
        held = (self.default_pool, self.default_grade)
        if line.unit_id is not None and line.from_location_id is not None:
            held = self.held.get(line.unit_id, held)
        pool_id, grade_id = line.pool_id or held[0], line.grade_id or held[1]
        found = (pool_id, grade_id, line.to_pool_id or pool_id, line.to_grade_id or grade_id)
        if any(pk not in self.pools for pk in found[::2]) or any(pk not in self.grades for pk in found[1::2]):
            raise NotFoundError()
        return found

    def check_arrival(self, item: Item, pool_id: uuid.UUID, grade_id: uuid.UUID, field: str) -> None:
        """Stock entering a pool and grade: both in use, and the pool one the item may be held in."""
        if not self.pools[pool_id].is_active:
            raise _invalid(f"{field}.pool", "This pool is deactivated.", "এই পুলটি নিষ্ক্রিয়।", "inactive")
        if not self.grades[grade_id].is_active:
            raise _invalid(f"{field}.grade", "This grade is deactivated.", "এই গ্রেডটি নিষ্ক্রিয়।", "inactive")
        if (allowed := self.allowed.get(item.pk)) and pool_id not in allowed:
            code = self.pools[pool_id].code
            raise _refused(
                "pool_not_allowed",
                f"{item.code} is not held in pool {code}.",
                f"{item.code} {code} পুলে রাখা যায় না।",
                field,
            )


# ---------------------------------------------------------------- validation and lookup
def _check_header(request: PostingRequest) -> None:
    organization = request.organization
    if request.txn_type not in SHAPES:
        raise _invalid("txn_type", "Unknown transaction type.", "অজানা লেনদেনের ধরন।", "invalid_choice")
    if not request.lines:
        raise _invalid("lines", "Add at least one line.", "অন্তত একটি লাইন যোগ করুন।", "required")
    if len(request.source_doc_type) > 40:
        raise _invalid("source_doc_type", "Too long.", "অনেক বড়।", "max_length")
    if request.txn_type == TransactionType.ISSUE and request.counterparty_id is None:
        raise _invalid("counterparty", "An issue needs a receiver.", "প্রদানের জন্য গ্রহীতা আবশ্যক।", "required")
    if request.counterparty_id is not None:
        masterdata.party_for_document(organization, request.counterparty_id)
    if request.txn_type in REASON_REQUIRED and not request.reason_code:
        raise _invalid("reason_code", "A reason is required.", "কারণ আবশ্যক।", "required")


def _check_reason(request: PostingRequest, lines: list[_Line]) -> None:
    if not request.reason_code:
        return
    reason = (
        AdjustmentReason.objects.for_org(request.organization).filter(code=request.reason_code, is_active=True).first()
    )  # fmt: skip
    if reason is None:
        raise _invalid("reason_code", "Unknown reason.", "অজানা কারণ।", "not_found")
    for line in lines:
        wrong_in = reason.direction == ReasonDirection.DECREASE and line.source is None
        wrong_out = reason.direction == ReasonDirection.INCREASE and line.target is None
        if wrong_in or wrong_out:
            raise _invalid(
                "reason_code",
                "This reason does not fit the direction of the adjustment.",
                "এই কারণটি সমন্বয়ের দিকের সঙ্গে মেলে না।",
                "wrong_direction",
            )


def _check_shape(txn_type: str, line: PostingLine, field: str) -> None:
    has_from, has_to = line.from_location_id is not None, line.to_location_id is not None
    if has_from != (line.from_status_id is not None) or has_to != (line.to_status_id is not None):
        raise _invalid(field, "A location and its status go together.", "অবস্থান ও অবস্থা একসঙ্গে দিতে হবে।")
    shape = SHAPES[txn_type]
    fits = {
        "in": has_to and not has_from,
        "out": has_from and not has_to,
        "both": has_from and has_to,
        "one": has_from != has_to,
    }[shape]
    if not fits:
        raise _invalid(
            field, "The from / to locations do not fit this transaction.", "উৎস / গন্তব্য এই লেনদেনের সঙ্গে মেলে না।"
        )
    same_place = line.from_location_id == line.to_location_id
    if txn_type == TransactionType.STATUS_CHANGE and not same_place:
        raise _invalid(field, "A status change stays in one location.", "অবস্থা পরিবর্তন একই অবস্থানে হয়।")
    if txn_type == TransactionType.POOL_MOVE:
        if not same_place or line.from_status_id != line.to_status_id:
            raise _invalid(
                field, "A pool move stays in one location and status.", "পুল স্থানান্তর একই অবস্থান ও অবস্থায় হয়।"
            )
        return
    if line.to_pool_id is not None or line.to_grade_id is not None:
        raise _invalid(
            field, "Only a pool move changes the pool or grade.", "শুধু পুল স্থানান্তরেই পুল বা গ্রেড বদলায়।"
        )
    if has_from and has_to and same_place and line.from_status_id == line.to_status_id:
        raise _invalid(field, "Nothing would move.", "কিছুই সরবে না।", "no_change")


def _decimal(value: Any, field: str) -> Decimal:
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        raise _invalid(field, "Enter a number.", "একটি সংখ্যা লিখুন।") from None


def _check_cost(value: Any, field: str) -> None:
    """At most the six decimals the column keeps: a rounded price would not match its own replay, nor its value."""
    if isinstance(value, float):
        raise TypeError("Money is Decimal, never float.")
    cost = _decimal(value, field)
    if not cost.is_finite() or cost < 0 or cost >= COST_LIMIT or cost != cost.quantize(QUANTITY_STEP):
        raise _invalid(
            field, "The cost is zero or more with at most six decimals.", "দর শূন্য বা বেশি, সর্বোচ্চ ছয় দশমিক।"
        )


def _quantity(value: Any, uom: UOM, base: UOM, item: Item, field: str) -> tuple[Decimal, Decimal]:
    if isinstance(value, float):
        raise TypeError("Quantities are Decimal, never float.")
    qty = _decimal(value, f"{field}.qty")
    if not qty.is_finite() or qty <= 0 or qty >= QUANTITY_LIMIT or qty != qty.quantize(QUANTITY_STEP):
        raise _invalid(
            f"{field}.qty",
            "The quantity is above zero with at most six decimals.",
            "পরিমাণ শূন্যের বেশি এবং সর্বোচ্চ ছয় দশমিক।",
        )
    converted = masterdata.convert(qty, uom, base, item)
    if converted <= 0 or converted >= QUANTITY_LIMIT:
        raise _invalid(f"{field}.qty", "The quantity is out of range.", "পরিমাণ সীমার বাইরে।", "out_of_range")
    for unit, amount in ((uom, qty), (base, converted)):
        if not unit.decimals_allowed and amount != amount.to_integral_value():
            raise _invalid(
                f"{field}.qty",
                f"{unit.code} is counted in whole numbers.",
                f"{unit.code} পূর্ণ সংখ্যায় গোনা হয়।",
                "whole_number",
            )
    return qty, converted


def _resolve(request: PostingRequest) -> list[_Line]:
    """Lock the places and items the request names and look everything up. Another organization's row: 404."""
    organization = request.organization
    for number, line in enumerate(request.lines):
        _check_shape(request.txn_type, line, f"lines[{number}]")

    warehouse = Warehouse.objects.for_org(organization).filter(pk=request.warehouse_id).first()
    if warehouse is None:
        raise NotFoundError()
    wanted = {pk for x in request.lines for pk in (x.from_location_id, x.to_location_id) if pk is not None}
    destinations = {
        x.to_location_id for x in request.lines if x.to_location_id and x.to_location_id != x.from_location_id
    }
    locations = warehouse_services.lock_for_posting(organization, wanted, destinations)

    item_ids = {x.item_id for x in request.lines}
    masterdata.mark_has_movements(organization, item_ids)
    items = {
        x.pk: x for x in Item.objects.select_related("base_uom").filter(organization=organization, pk__in=item_ids)
    }
    uoms = {x.pk: x for x in UOM.objects.filter(organization=organization, pk__in={x.uom_id for x in request.lines})}
    statuses = {x.pk: x for x in InventoryStatus.objects.for_org(organization)}
    dimensions = _Dimensions(request)

    result = []
    for number, line in enumerate(request.lines):
        field = f"lines[{number}]"
        item, uom = items.get(line.item_id), uoms.get(line.uom_id)
        if item is None or uom is None:
            raise NotFoundError()
        if not uom.is_active:
            raise _invalid(f"{field}.uom", "This unit is deactivated.", "এই এককটি নিষ্ক্রিয়।", "inactive")
        places: list[Location | None] = []
        for pk in (line.from_location_id, line.to_location_id):
            if pk is not None and pk not in locations:
                raise NotFoundError()
            places.append(locations[pk] if pk is not None else None)
        source, target = places
        for status_id in (line.from_status_id, line.to_status_id):
            if status_id is not None and status_id not in statuses:
                raise NotFoundError()
        from_status = statuses[line.from_status_id] if line.from_status_id else None
        to_status = statuses[line.to_status_id] if line.to_status_id else None
        if to_status is not None and not to_status.is_active:
            raise _invalid(f"{field}.to_status", "This status is deactivated.", "এই অবস্থাটি নিষ্ক্রিয়।", "inactive")

        other_allowed = request.txn_type == TransactionType.TRANSFER_DISPATCH
        if (source is not None and source.warehouse_id != warehouse.pk) or (
            target is not None and target.warehouse_id != warehouse.pk and not other_allowed
        ):
            raise _invalid(
                field, "The location is not in this warehouse.", "অবস্থানটি এই গুদামের নয়।", "wrong_warehouse"
            )
        if request.txn_type == TransactionType.ISSUE and from_status and not from_status.available_for_issue:
            raise _refused(
                "status_not_issuable",
                f"Stock in status {from_status.code} cannot be issued.",
                f"{from_status.code} অবস্থার মজুত প্রদান করা যায় না।",
                field,
            )
        qty, base_qty = _quantity(line.qty, uom, item.base_uom, item, field)
        if line.unit_cost is not None:
            _check_cost(line.unit_cost, f"{field}.unit_cost")
        checked = _Line(
            item, qty, uom, base_qty, source, target, from_status, to_status, line.lot_id, line.unit_id,
            line.unit_cost, line.remarks, line.serial_no, line.cascaded, line.reservation_id,
            *dimensions.of(line),
        )  # fmt: skip
        if request.txn_type == TransactionType.POOL_MOVE and not checked.rebuckets and not line.cascaded:
            raise _invalid(field, "Nothing would move.", "কিছুই সরবে না।", "no_change")
        # an arrival is checked: stock coming in, or changing its pool or grade
        if target is not None and (source is None or checked.rebuckets):
            dimensions.check_arrival(item, checked.to_pool_id, checked.to_grade_id, field)

        if source is not None:
            warehouse_selectors.ensure_can_post_to(source, warehouse_selectors.Direction.OUT)
        if checked.arrives and target is not None:
            warehouse_selectors.ensure_can_post_to(target, warehouse_selectors.Direction.IN)
            if not item.is_active:
                raise _refused(
                    "item_inactive",
                    "A deactivated item cannot receive stock.",
                    "নিষ্ক্রিয় পণ্যে মজুত যোগ করা যায় না।",
                    field,
                )
            warehouse_selectors.ensure_item_allowed(item, target.warehouse_id)
        result.append(checked)
    return result


# ---------------------------------------------------------------- capacity
def _capacity_warnings(lines: list[_Line]) -> list[str]:
    """Quantity capacity of the destinations (weight and volume are unknown: items carry neither). Only items with a
    conversion to the location's capacity unit count. HARD refuses (422 `capacity_exceeded`), SOFT warns."""
    adding: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    places: dict[uuid.UUID, Location] = {}
    items: dict[uuid.UUID, Item] = {}
    for line in lines:
        if line.arrives and line.target is not None and line.target.capacity_qty is not None:
            places[line.target.pk] = line.target
            items[line.item.pk] = line.item
            adding[line.target.pk][line.item.pk] += line.base_qty

    warnings = []
    for pk, location in places.items():
        unit = location.capacity_uom
        if unit is None:
            continue

        held: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
        others: dict[uuid.UUID, Item] = {}
        for row in InventoryBalance.objects.select_related("item__base_uom").filter(
            organization_id=location.organization_id, location_id=pk, on_hand__gt=0
        ):
            held[row.item_id] += row.on_hand
            others[row.item_id] = row.item
        result = warehouse_selectors.ensure_capacity(
            location,
            current=warehouse_selectors.Usage(qty=selectors.in_unit(unit, held, others)),
            adding=warehouse_selectors.Usage(qty=selectors.in_unit(unit, adding[pk], items)),
        )
        if not result.fits:
            warnings.append(f"capacity_exceeded:{location.full_code}")
    return warnings


# ---------------------------------------------------------------- balances
def _lock_balances(organization: Organization, keys: list[Key], actor: User | None) -> dict[Key, InventoryBalance]:
    """Create the missing rows, then lock every row of the posting, both in the one fixed order."""
    keys = sorted(keys, key=_order)
    InventoryBalance.objects.bulk_create(
        [
            InventoryBalance(
                organization=organization, warehouse_id=w, location_id=loc, item_id=i, lot_id=lot, unit_id=unit,
                status_id=status, pool_id=pool, grade_id=grade, created_by=actor, updated_by=actor,
            )
            for w, loc, i, lot, unit, status, pool, grade in keys
        ],
        ignore_conflicts=True,
    )  # fmt: skip
    match = Q()
    for w, loc, i, lot, unit, status, pool, grade in keys:
        match |= Q(
            warehouse_id=w, location_id=loc, item_id=i, lot_id=lot, unit_id=unit, status_id=status, pool_id=pool,
            grade_id=grade,
        )  # fmt: skip
    rows = (
        InventoryBalance.objects.select_for_update()
        .filter(match, organization=organization)
        .order_by(
            "warehouse_id", "location_id", "item_id", F("lot_id").asc(nulls_first=True),
            F("unit_id").asc(nulls_first=True), "status_id", "pool_id", "grade_id",
        )
    )  # fmt: skip
    return {key_of(r): r for r in rows}


def _consume(organization: Organization, lines: list[_Line], actor: User | None) -> dict[Key, Decimal]:
    """Use up the reservations the lines name, before the balances are locked. Returns what each balance holds less."""
    wanted = [x for x in lines if x.reservation_id is not None]
    if not wanted:
        return {}
    found = {
        x.pk: x
        for x in StockReservation.objects.for_org(organization)
        .select_for_update()
        .filter(pk__in={x.reservation_id for x in wanted})
        .order_by("id")
    }
    consumed: dict[Key, Decimal] = defaultdict(lambda: ZERO)
    for line in wanted:
        row = found.get(line.reservation_id)  # type: ignore[arg-type]
        if row is None:
            raise NotFoundError()
        held = key_of(row)
        if (
            row.state != ReservationState.ACTIVE
            or line.source is None
            or line.from_status is None
            or _key(line, line.sides()[0]) != held
            or line.base_qty > row.qty - row.used
        ):
            raise InvalidState("The reservation does not cover this.", message_bn="সংরক্ষণটি এই পরিমাণের জন্য নয়।")
        row.used += line.base_qty
        consumed[held] += line.base_qty
    for row in found.values():
        row.state = ReservationState.CONSUMED if row.used == row.qty else row.state
        row.updated_by = actor
        row.save(update_fields=["used", "state", "updated_by", "updated_at"])
    return consumed


def change_reserved(organization: Organization, changes: dict[Key, Decimal], actor: User | None) -> None:
    """Hold back (positive) or give back (negative) stock of some balances, under the posting locks. 422
    `insufficient_stock` when a balance has less free than asked; nothing is written then. Only for
    `services/reservations.py`, inside its transaction."""
    rows = _lock_balances(organization, list(changes), actor)
    short: list[dict[str, object]] = []
    for number, (key, change) in enumerate(changes.items()):
        row = rows[key]
        if change > 0 and row.reserved + change > row.on_hand:
            en = f"Not enough stock: {change:f} needed, {max(row.on_hand - row.reserved, ZERO):f} available."
            short.append({"field": f"lines[{number}]", "code": "insufficient_stock", "message": en})
    if short:
        raise UnprocessableError(
            "Not enough stock.", message_bn="পর্যাপ্ত মজুত নেই।", code="insufficient_stock", details=short
        )
    for key, change in changes.items():
        InventoryBalance.objects.filter(pk=rows[key].pk).update(
            reserved=F("reserved") + change,
            version=F("version") + 1,
            updated_at=timezone.now(),
            updated_by=actor,
        )
    pairs = [(key[2], key[0]) for key in changes]  # (item, warehouse)
    events.publish("inventory.reserved_changed", organization_id=organization.pk, pairs=pairs)


def _check_availability(
    lines: list[_Line],
    net: dict[Key, Decimal],
    rows: dict[Key, InventoryBalance],
    allowed: dict[Key, bool],
    consumed: dict[Key, Decimal],
) -> None:
    """A balance that goes down must not end below what is reserved, unless the warehouse allows negative stock (and
    then nothing may be reserved)."""
    short: list[dict[str, object]] = []
    for key, change in net.items():
        row = rows[key]
        after = row.on_hand + change
        reserved = row.reserved - consumed.get(key, ZERO)
        if change >= 0 or after >= reserved or (allowed[key] and reserved == 0):
            continue
        number, line = next(
            (n, x) for n, x in enumerate(lines) if x.source is not None and x.from_status is not None
            and _key(x, x.sides()[0]) == key
        )  # fmt: skip
        available = row.on_hand - reserved
        en = f"Not enough stock of {line.item.code}: {-change} needed, {available} available."
        short.append({"field": f"lines[{number}]", "code": "insufficient_stock", "message": en})
    if short:
        raise UnprocessableError(
            "Not enough stock.", message_bn="পর্যাপ্ত মজুত নেই।", code="insufficient_stock", details=short
        )


# ---------------------------------------------------------------- valuation
# (line number, location, status, pool, grade) -> (signed value of that movement, its valuation pool)
type Priced = dict[tuple[int, uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID], tuple[Decimal, Any]]


def _value(valuation: Valuation, lines: list[_Line], original: InventoryTransaction | None) -> tuple[Priced, Decimal]:
    """The money of every movement, and the amount of the document (each line counted once)."""
    priced: Priced = {}
    total = ZERO
    if original is None:

        def pool_of(line: _Line, location: Location | None) -> Any:
            if location is None:
                return None
            return valuation.key(line.item.pk, location.warehouse_id, line.lot_id, line.unit_id)

        pools = [(pool_of(x, x.source), pool_of(x, x.target)) for x in lines]
        valuation.lock(key for pair in pools for key in pair if key is not None)
        for number, (line, (source, target)) in enumerate(zip(lines, pools, strict=True), start=1):
            cost = None if line.unit_cost is None else money(line.qty * line.unit_cost)  # per unit as entered
            out, arrived = valuation.line(line.item, line.base_qty, cost, source, target)
            for side in line.sides():
                value, row = (-out, source) if side.change < 0 else (arrived, target)
                priced[(number, side.location.pk, side.status.pk, side.pool_id, side.grade_id)] = (
                    value,
                    valuation.row(row),
                )
            total += out if line.source is not None else arrived
        return priced, total

    movements = list(
        InventoryMovement.objects.filter(organization_id=original.organization_id, txn=original)
        .select_related("line", "valuation")
        .order_by("line__line_no", "qty_delta")
    )
    per_line: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for movement, value in zip(movements, valuation.reverse(original, movements), strict=True):
        number = movement.line.line_no
        pool = None
        if movement.valuation is not None:
            row = movement.valuation
            pool = valuation.row((row.item_id, row.warehouse_id, row.lot_id, row.unit_id))
        place = (number, movement.location_id, movement.status_id, movement.pool_id, movement.grade_id)
        priced[place] = (value, pool)
        per_line[number] = max(per_line[number], abs(value))
    return priced, sum(per_line.values(), ZERO)


# ---------------------------------------------------------------- writing
def _write(
    request: PostingRequest,
    lines: list[_Line],
    actor: User | None,
    key: str,
    method: str,
    units: dict[uuid.UUID, Any],
    original: InventoryTransaction | None = None,
) -> PostingResult:
    organization = request.organization
    reversing = original is not None
    txn_type = TransactionType.REVERSAL if reversing else request.txn_type
    warnings = [] if reversing else _capacity_warnings(lines)

    net: dict[Key, Decimal] = defaultdict(lambda: ZERO)
    serialized: set[Key] = set()
    for line in lines:
        for side in line.sides():
            balance_key = _key(line, side)
            net[balance_key] += side.change
            if line.unit_id is not None or line.item.tracking_mode == Tracking.SERIALIZED:
                serialized.add(balance_key)
    setting = {
        w: bool(settings_selectors.get(ALLOW_NEGATIVE_SETTING, org=organization, warehouse=w))
        for w in {k[0] for k in net}
    }
    # A reversal never takes a balance below zero, and a serialized item never goes below zero.
    allowed = {k: setting[k[0]] and k not in serialized and not reversing for k in net}
    consumed = _consume(organization, lines, actor)
    rows = _lock_balances(organization, list(net), actor)
    _check_availability(lines, net, rows, allowed, consumed)

    now: datetime = timezone.now()
    warehouse = Warehouse.objects.for_org(organization).get(pk=request.warehouse_id)
    txn = InventoryTransaction.objects.create(
        organization=organization,
        number=f"~{uuid.uuid4().hex}",  # a placeholder until the draft becomes POSTED below
        txn_type=txn_type,
        warehouse=warehouse,
        counterparty_id=request.counterparty_id,
        reason_code=request.reason_code,
        remarks=request.remarks,
        source_doc_type=request.source_doc_type,
        source_doc_id=request.source_doc_id,
        reverses=original,
        idempotency_key=key,
        created_by=actor,
        updated_by=actor,
    )
    valuation = Valuation(organization, method, actor, now)
    priced, total = _value(valuation, lines, original)
    running = {k: rows[k].on_hand for k in net}
    worth: dict[Key, Decimal] = defaultdict(lambda: ZERO)
    movements = []
    # in one statement: a mass issue has hundreds of lines (7.4)
    stored_lines = TransactionLine.objects.bulk_create(
        TransactionLine(
            organization=organization, txn=txn, line_no=number, item=line.item, qty=line.qty, uom=line.uom,
            base_qty=line.base_qty, from_location=line.source, to_location=line.target, from_status=line.from_status,
            to_status=line.to_status, lot_id=line.lot_id, unit_id=line.unit_id, unit_cost=line.unit_cost,
            remarks=line.remarks, cascaded=line.cascaded, pool_id=line.pool_id, grade_id=line.grade_id,
            to_pool_id=line.to_pool_id if line.to_pool_id != line.pool_id else None,
            to_grade_id=line.to_grade_id if line.to_grade_id != line.grade_id else None,
            created_by=actor, updated_by=actor,
        )
        for number, line in enumerate(lines, start=1)
    )  # fmt: skip
    for number, (line, stored) in enumerate(zip(lines, stored_lines, strict=True), start=1):
        for side in line.sides():
            location, status, change = side.location, side.status, side.change
            balance_key = _key(line, side)
            running[balance_key] += change
            value, pool = priced[(number, location.pk, status.pk, side.pool_id, side.grade_id)]
            worth[balance_key] += value
            movements.append(
                InventoryMovement(
                    organization=organization, txn=txn, line=stored, item=line.item,
                    warehouse_id=location.warehouse_id, location=location, lot_id=line.lot_id, unit_id=line.unit_id,
                    status=status, pool_id=side.pool_id, grade_id=side.grade_id, qty_delta=change,
                    value_delta=value, valuation=pool,
                    unit_cost=money(abs(value) / abs(change)),
                    balance_after=running[balance_key], posted_at=now, posted_by=actor,
                )
            )  # fmt: skip
    InventoryMovement.objects.bulk_create(movements)
    valuation.save(txn)

    # what leaves first: a unit must never be in two places, not even between two of these statements. Rows that
    # change alike (the hundreds of units of a mass issue) are changed by one statement.
    alike: dict[tuple[Decimal, Decimal, Decimal, Decimal, bool], list[uuid.UUID]] = defaultdict(list)
    for balance_key, row in rows.items():
        after = running[balance_key]
        # stays set while the row is below zero, so switching the setting off does not block the receipts that
        # bring it back
        negative = balance_key not in serialized and (setting[balance_key[0]] or after < 0)
        change_of_row = (net[balance_key], after, consumed.get(balance_key, ZERO), worth[balance_key], negative)
        alike[change_of_row].append(row.pk)
    for (_, after, used, value_change, negative), pks in sorted(alike.items(), key=lambda pair: pair[0][0]):
        InventoryBalance.objects.filter(pk__in=pks).update(
            on_hand=after,
            reserved=F("reserved") - used,
            value=F("value") + value_change,
            allow_negative=negative,
            last_movement_at=now,
            version=F("version") + 1,
            updated_at=now,
            updated_by=actor,
        )

    created: dict[uuid.UUID, Decimal] = {}  # what the units this posting brought in cost
    for number, line in enumerate(lines, start=1):
        unit = units.get(line.unit_id) if line.unit_id else None
        if not reversing and unit is not None and unit.acquired_cost is None and line.source is None:
            side = line.sides()[0]  # only a target: nothing left anywhere
            created[unit.pk] = priced[(number, side.location.pk, side.status.pk, side.pool_id, side.grade_id)][0]
    tracking.record(lines, units, created, request.counterparty_id if not reversing else None, txn, actor)

    txn.number = settings_services.next_number(
        organization,
        f"inventory.{txn_type.lower()}",
        timezone.localdate(now),
        default_prefix=NUMBER_PREFIXES[txn_type],
        warehouse_id=txn.warehouse_id,
    )
    txn.state, txn.posted_at, txn.posted_by = TransactionState.POSTED, now, actor
    txn.total_value = money(total)
    txn.save()

    went_negative = any(change < 0 and running[k] < 0 for k, change in net.items())
    summary = {"number": txn.number, "txn_type": txn.txn_type, "lines": len(lines)}
    audit.record(
        actor, "inventory.transaction.posted", txn, {"after": summary}, org_unit_id=warehouse.org_unit_id
    )  # fmt: skip
    payload = {"organization_id": organization.pk, "transaction_id": txn.pk}
    events.publish("inventory.posted", **payload)
    if went_negative:
        warnings.append("negative_stock")
        audit.record(
            actor, "inventory.transaction.negative_stock", txn, {"after": summary}, org_unit_id=warehouse.org_unit_id
        )  # fmt: skip
        events.publish("inventory.negative_stock_warning", **payload)
    for hook in _posted_hooks:
        hook(txn, original, actor)
    return PostingResult(txn, warnings=tuple(warnings))


type ReversalHook = Callable[[InventoryTransaction, InventoryTransaction, User | None], None]
_reversal_hooks: dict[str, ReversalHook] = {}
_reversal_locks: dict[str, Callable[[InventoryTransaction], None]] = {}


def on_reversal(
    source_doc_type: str, hook: ReversalHook, *, lock: Callable[[InventoryTransaction], None] | None = None
) -> None:
    """`hook(original, reversal, actor)` runs inside the reversal of that kind of document; raising refuses it. `lock`
    takes the document's row before any unit, place or balance, the order the document's own steps use."""
    _reversal_hooks[source_doc_type] = hook
    if lock is not None:
        _reversal_locks[source_doc_type] = lock


type PostedHook = Callable[[InventoryTransaction, "InventoryTransaction | None", User | None], None]
_posted_hooks: list[PostedHook] = []


def on_posted(hook: PostedHook) -> None:
    """`hook(txn, reversed_original_or_None, actor)` runs inside every posting's database transaction, after the ledger
    is written: for records that must agree with the ledger (custody, 9.6). Raising refuses the whole posting."""
    if hook not in _posted_hooks:
        _posted_hooks.append(hook)


# ---------------------------------------------------------------- the two public functions
LineCheck = Callable[[PostingRequest], None]
_line_checks: list[LineCheck] = []


def register_line_check(check: LineCheck) -> None:
    """`check(request)` runs before anything is written, once the lines are known to be the organization's; raising
    refuses the whole posting (the identification policies, 7.3)."""
    if check not in _line_checks:
        _line_checks.append(check)


def post_transaction(request: PostingRequest, actor: User | None, idempotency_key: str) -> PostingResult:
    """Post one stock document. The same actor and key again returns the first result (`replayed`); the same key with
    a different request is 409 `idempotency_conflict`. Refusals: 400 (badly formed), 404 (not this organization's),
    422 `insufficient_stock`, `location_not_postable`, `item_not_allowed`, `item_inactive`, `status_not_issuable`,
    `capacity_exceeded`. `actor` None is the system."""
    key = str(idempotency_key or "").strip()
    if not key or len(key) > 64:
        raise _invalid("idempotency_key", "A key of 1 to 64 characters is required.", "কী আবশ্যক।", "required")

    def work() -> PostingResult:
        earlier = _claim_key(request.organization, actor, key)
        if earlier is not None:
            if not _same_request(earlier, request):
                raise IdempotencyConflict()
            return PostingResult(earlier, replayed=True)
        _check_header(request)
        method = _valuation_method(request.organization)
        named = tuple(replace(x, cascaded=False) for x in request.lines)
        units = tracking.lock_units(request.organization, {x.unit_id for x in named if x.unit_id})
        lines = _resolve(replace(request, lines=tracking.with_contents(named, units)))
        _check_reason(request, lines)
        lines = tracking.resolve(
            request.organization, request.txn_type, lines, units, actor, timezone.localdate(timezone.now())
        )
        tracking.check_structure(lines, units)
        for check in _line_checks:
            check(request)
        return _write(request, lines, actor, key, method, units)

    return _retrying(work)


def reverse_transaction(txn: InventoryTransaction, actor: User | None, reason: str) -> PostingResult:
    """Post the exact opposite of a POSTED transaction and link the two. 409 `invalid_state` when it is not POSTED (so
    a second reversal fails) or is itself a reversal; 422 `insufficient_stock` when the stock has since moved on,
    whatever the negative-stock setting says. Deactivated items and item policies do not stop an undo; a blocked
    location does."""
    reason = (reason or "").strip()
    if not reason:
        raise _invalid("reason", "Say why it is reversed.", "রিভার্স করার কারণ লিখুন।", "required")

    def work() -> PostingResult:
        original = (
            InventoryTransaction.objects.select_for_update(of=("self",))
            .select_related("organization")
            .filter(pk=txn.pk, organization_id=txn.organization_id)
            .first()
        )
        if original is None:
            raise NotFoundError()
        if original.state != TransactionState.POSTED or original.txn_type == TransactionType.REVERSAL:
            raise InvalidState()
        if lock := _reversal_locks.get(original.source_doc_type):
            lock(original)
        method = _valuation_method(original.organization)
        stored = list(
            original.lines.select_related("item__base_uom", "uom", "from_status", "to_status").order_by("line_no")
        )
        units = tracking.lock_units(original.organization, {x.unit_id for x in stored if x.unit_id})
        wanted = {pk for x in stored for pk in (x.from_location_id, x.to_location_id) if pk is not None}
        places = warehouse_services.lock_for_posting(original.organization, wanted, ())
        lines = [
            _Line(
                x.item, x.qty, x.uom, x.base_qty,
                source=places[x.to_location_id] if x.to_location_id else None,
                target=places[x.from_location_id] if x.from_location_id else None,
                from_status=x.to_status, to_status=x.from_status, lot_id=x.lot_id, unit_id=x.unit_id,
                unit_cost=x.unit_cost, remarks=x.remarks, cascaded=x.cascaded,
                pool_id=x.to_pool_id or x.pool_id, grade_id=x.to_grade_id or x.grade_id,
                to_pool_id=x.pool_id, to_grade_id=x.grade_id,
            )
            for x in stored
        ]  # fmt: skip
        for line in lines:
            if line.source is not None:
                warehouse_selectors.ensure_can_post_to(line.source, warehouse_selectors.Direction.OUT)
            if line.arrives and line.target is not None:
                warehouse_selectors.ensure_can_post_to(line.target, warehouse_selectors.Direction.IN)
        tracking.check_structure(lines, units)
        request = PostingRequest(
            organization=original.organization,
            txn_type=TransactionType.REVERSAL,
            warehouse_id=original.warehouse_id,
            lines=(),
            counterparty_id=original.counterparty_id,
            remarks=reason,
            source_doc_type=original.source_doc_type,
            source_doc_id=original.source_doc_id,
        )
        result = _write(request, lines, actor, "", method, units, original=original)
        reversal = result.transaction
        original.state, original.reversed_by, original.updated_by = TransactionState.REVERSED, reversal, actor
        original.save(update_fields=["state", "reversed_by", "updated_at", "updated_by"])
        audit.record(
            actor,
            "inventory.transaction.reversed",
            original,
            {"after": {"reversed_by": reversal.number, "reason": reason}},
            org_unit_id=original.warehouse.org_unit_id,
        )
        events.publish(
            "inventory.reversed", organization_id=original.organization_id, transaction_id=original.pk
        )  # fmt: skip
        hook = _reversal_hooks.get(original.source_doc_type)
        if hook is not None:
            hook(original, reversal, actor)
        return result

    return _retrying(work)
