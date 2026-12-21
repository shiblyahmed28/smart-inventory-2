"""Inter-warehouse transfers with goods on the road (6.5, B12).

DRAFT → (APPROVED, which reserves) → DISPATCHED → PARTIALLY_RECEIVED → RECEIVED. Dispatch moves the stock into the
destination's IN_TRANSIT location; receiving takes it out of there. What never arrives stays in transit until it is
written off or sent back (then CLOSED). Sending needs the permission and the scope of the source warehouse, receiving
and resolving those of the destination.
FUTURE(12.5): a gate pass for the goods on the road."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.masterdata import services as masterdata
from apps.masterdata.models import UOM, Item, Tracking
from apps.warehouses import selectors as warehouse_selectors
from apps.warehouses.models import Location
from apps.workflow.services import engine as approvals
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import (
    InvalidState,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
    ValidationFailed,
)
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope
from core.settings_registry import selectors as settings_selectors
from core.settings_registry import services as settings_services

from .. import selectors
from ..models import (
    InventoryTransaction,
    StockTransfer,
    StockTransferEvent,
    StockTransferLine,
    TransactionState,
    TransactionType,
    TransferEventKind,
    TransferState,
)
from . import reservations
from .dimensions import Resolver
from .documents.stock_in import default_location
from .posting import Identification, PostingLine, PostingRequest, PostingResult, on_reversal, post_transaction

SOURCE_DOC_TYPE = "inventory.stocktransfer"
APPROVAL_SETTING = "inventory.transfer_approval"
APPROVAL_TYPE = "transfer"
CREATE = "inventory.transfer.create"
APPROVE = "inventory.transfer.approve"
DISPATCH = "inventory.transfer.dispatch"
RECEIVE = "inventory.transfer.receive"
MAX_LINES = 500
HEADER_FIELDS = ("reference_no", "remarks")
OPEN = (TransferState.DISPATCHED, TransferState.PARTIALLY_RECEIVED)
RECEIVABLE_AS = ("AVAILABLE", "DAMAGED")


@dataclass(frozen=True)
class TransferLine:
    item_id: uuid.UUID
    qty: Decimal
    from_location_id: uuid.UUID
    uom_id: uuid.UUID | None = None  # None: the item's base unit
    lot_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    remarks: str = ""
    pool_id: uuid.UUID | None = None  # None: the unit's own, else the default (CR-101)
    grade_id: uuid.UUID | None = None
    identification_method: str = "MANUAL"
    scanned_values: tuple[str, ...] = ()


@dataclass(frozen=True)
class Part:
    """Part of one line: `qty` in the base unit (None: all that is still on the road)."""

    line_id: uuid.UUID
    qty: Decimal | None = None
    location_id: uuid.UUID | None = None  # receiving: where to put it
    status_code: str = "AVAILABLE"  # receiving: AVAILABLE or DAMAGED


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _refused(code: str, en: str, bn: str, field: str = "lines") -> UnprocessableError:
    return UnprocessableError(en, message_bn=bn, code=code, details=[{"field": field, "code": code, "message": en}])


def check_scope(actor: User, organization: Organization, permission: str, warehouse_id: uuid.UUID) -> None:
    """403 without the permission; a warehouse outside its scope, or of another organization, is 404."""
    scope = effective_scope(actor, organization, permission)
    if not scope.granted:
        raise PermissionDeniedError()
    if not warehouse_selectors.warehouses_in_scope(organization, scope).filter(pk=warehouse_id).exists():
        raise NotFoundError()


def _summary(transfer: StockTransfer) -> dict[str, Any]:
    return {"state": transfer.state, "reference_no": transfer.reference_no, "remarks": transfer.remarks}


def _audit(actor: User | None, action: str, transfer: StockTransfer, before: dict[str, Any]) -> None:
    changes = audit.diff(before, _summary(transfer))
    audit.record(
        actor, f"inventory.transfer.{action}", transfer, changes,
        org_unit_id=transfer.source_warehouse.org_unit_id,
    )  # fmt: skip


def _locked(organization: Organization, pk: uuid.UUID) -> StockTransfer:
    transfer = (
        StockTransfer.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("source_warehouse", "destination_warehouse", "organization")
        .filter(pk=pk)
        .first()
    )
    if transfer is None:
        raise NotFoundError()
    return transfer


def _write_lines(
    actor: User, organization: Organization, transfer: StockTransfer, lines: Sequence[TransferLine]
) -> None:
    if not 1 <= len(lines) <= MAX_LINES:
        raise _invalid("lines", f"A transfer has 1 to {MAX_LINES} lines.", "লাইন সংখ্যা সঠিক নয়।", "out_of_range")
    items = {
        x.pk: x
        for x in Item.objects.select_related("base_uom").filter(
            organization=organization, pk__in={x.item_id for x in lines}
        )
    }
    uoms = {x.pk: x for x in UOM.objects.filter(organization=organization, pk__in={x.uom_id for x in lines})}
    locations = {
        x.pk: x for x in warehouse_selectors.locations(organization).filter(pk__in={x.from_location_id for x in lines})
    }
    lots = dict(
        selectors.lots(organization).filter(pk__in={x.lot_id for x in lines if x.lot_id}).values_list("pk", "item_id")
    )
    units = dict(
        selectors.units(organization)
        .filter(pk__in={x.unit_id for x in lines if x.unit_id})
        .values_list("pk", "item_id")
    )
    dimensions = Resolver(organization, [x.unit_id for x in lines])
    rows = []
    for number, line in enumerate(lines):
        field = f"lines[{number}]"
        item, location = items.get(line.item_id), locations.get(line.from_location_id)
        uom = uoms.get(line.uom_id) if line.uom_id else (item.base_uom if item else None)
        if item is None or location is None or uom is None:
            raise NotFoundError()
        if location.warehouse_id != transfer.source_warehouse_id or location.system_type == "IN_TRANSIT":
            raise _invalid(
                f"{field}.from_location",
                "Choose a location of the source warehouse.",
                "উৎস গুদামের একটি অবস্থান বেছে নিন।",
                "wrong_warehouse",
            )
        for pk, found, what in ((line.lot_id, lots, "lot"), (line.unit_id, units, "unit")):
            if pk is not None and found.get(pk) != item.pk:
                raise (
                    NotFoundError()
                    if pk not in found
                    else _invalid(f"{field}.{what}", "It belongs to another item.", "এটি অন্য পণ্যের।", "wrong_item")
                )
        if item.tracking_mode == Tracking.LOT and line.lot_id is None:
            raise _invalid(f"{field}.lot", "Choose the lot.", "লট বেছে নিন।", "required")
        if not line.qty > 0:
            raise _invalid(f"{field}.qty", "The quantity is above zero.", "পরিমাণ শূন্যের বেশি।")
        base = masterdata.convert(line.qty, uom, item.base_uom, item)
        if item.tracking_mode == Tracking.SERIALIZED and (line.unit_id is None or base != 1):
            raise _invalid(f"{field}.unit", "Choose the unit; one per line.", "ইউনিট বেছে নিন; প্রতি লাইনে একটি।")
        if base <= 0:
            raise _invalid(f"{field}.qty", "The quantity is out of range.", "পরিমাণ সীমার বাইরে।", "out_of_range")
        pool_id, grade_id = dimensions(line.pool_id, line.grade_id, line.unit_id)
        rows.append(
            StockTransferLine(
                pool_id=pool_id, grade_id=grade_id,
                organization=organization, transfer=transfer, line_no=number + 1, item=item, qty=line.qty, uom=uom,
                base_qty=base, from_location=location, lot_id=line.lot_id, unit_id=line.unit_id,
                remarks=line.remarks, identification_method=line.identification_method,
                scanned_values=list(line.scanned_values), created_by=actor, updated_by=actor,
            )
        )  # fmt: skip
    StockTransferLine.objects.bulk_create(rows)


def _warehouses(organization: Organization, source_id: uuid.UUID, destination_id: uuid.UUID) -> tuple[Any, Any]:
    found = {x.pk: x for x in warehouse_selectors.warehouses(organization).filter(pk__in=(source_id, destination_id))}
    if source_id == destination_id:
        raise _invalid(
            "destination_warehouse", "Choose another warehouse.", "অন্য একটি গুদাম বেছে নিন।", "same_warehouse"
        )
    if source_id not in found or destination_id not in found:
        raise NotFoundError()
    if not found[destination_id].is_active:
        raise _invalid("destination_warehouse", "This warehouse is deactivated.", "গুদামটি নিষ্ক্রিয়।", "inactive")
    return found[source_id], found[destination_id]


@transaction.atomic
def create(
    actor: User,
    organization: Organization,
    source_id: uuid.UUID,
    destination_id: uuid.UUID,
    header: dict[str, Any],
    lines: Sequence[TransferLine],
) -> StockTransfer:
    check_scope(actor, organization, CREATE, source_id)
    source, destination = _warehouses(organization, source_id, destination_id)
    day = timezone.localdate()
    number = settings_services.next_number(
        organization, SOURCE_DOC_TYPE, day, default_prefix="TRF", warehouse_id=source.pk
    )
    transfer = StockTransfer.objects.create(
        organization=organization, number=number, source_warehouse=source, destination_warehouse=destination,
        created_by=actor, updated_by=actor, **{n: header[n] for n in HEADER_FIELDS if n in header},
    )  # fmt: skip
    _write_lines(actor, organization, transfer, lines)
    _audit(actor, "created", transfer, {})
    return transfer


@transaction.atomic
def update(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    if_match: str | None,
    header: dict[str, Any],
    lines: Sequence[TransferLine] | None,
) -> StockTransfer:
    """A draft only; the two warehouses never change."""
    transfer = _locked(organization, pk)
    check_scope(actor, organization, CREATE, transfer.source_warehouse_id)
    transfer.check_if_match(if_match)
    if transfer.state != TransferState.DRAFT:
        raise InvalidState()
    before = _summary(transfer)
    for name in HEADER_FIELDS:
        if name in header:
            setattr(transfer, name, header[name])
    transfer.updated_by = actor
    transfer.save()
    if lines is not None:
        if transfer.events.exists():  # sent once, then reversed: the history points at these lines
            raise InvalidState(
                "These lines have a history. Dispatch or cancel this transfer and write another.",
                message_bn="এই লাইনগুলোর ইতিহাস আছে। স্থানান্তরটি প্রেরণ বা বাতিল করে নতুন একটি লিখুন।",
            )
        transfer.lines.all().delete()
        _write_lines(actor, organization, transfer, lines)
    approvals.withdraw(actor, organization, APPROVAL_TYPE, transfer.pk)
    _audit(actor, "updated", transfer, before)
    return transfer


def _hold(actor: User, organization: Organization, transfer: StockTransfer) -> None:
    """Approved: the stock is held for this transfer."""
    before = _summary(transfer)
    lines = list(transfer.lines.order_by("line_no"))
    held = reservations.reserve(
        actor,
        organization,
        [
            reservations.Hold(
                x.from_location_id, x.item_id, x.base_qty, x.lot_id, x.unit_id, pool_id=x.pool_id, grade_id=x.grade_id
            )
            for x in lines
        ],
        source_doc_type=SOURCE_DOC_TYPE,
        source_doc_id=transfer.pk,
        remarks=transfer.number,
    )
    for line, reservation in zip(lines, held, strict=True):
        line.reservation = reservation
    StockTransferLine.objects.bulk_update(lines, ["reservation"])
    transfer.state, transfer.approved_by, transfer.approved_at = TransferState.APPROVED, actor, timezone.now()
    transfer.updated_by = actor
    transfer.save()
    _audit(actor, "approved", transfer, before)


@transaction.atomic
def approve(actor: User, organization: Organization, pk: uuid.UUID) -> StockTransfer:
    """The caller's yes. Where the warehouse requires approval it goes through the approval chain, and the transfer
    stays a draft until the last step; otherwise "approve" only holds the stock."""
    transfer = _locked(organization, pk)
    check_scope(actor, organization, APPROVE, transfer.source_warehouse_id)
    if transfer.state != TransferState.DRAFT:
        raise InvalidState()
    if settings_selectors.get(APPROVAL_SETTING, org=organization, warehouse=transfer.source_warehouse_id):
        approvals.approve_now(actor, organization, APPROVAL_TYPE, transfer.pk)
    else:
        _hold(actor, organization, transfer)
    return _locked(organization, pk)


def approved(actor: User, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    """Called by the approval engine after the last step."""
    _hold(actor, organization, _locked(organization, pk))


def rejected(actor: User, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    transfer = _locked(organization, pk)
    before = _summary(transfer)
    transfer.state, transfer.updated_by = TransferState.CANCELLED, actor
    transfer.save()
    _audit(actor, "cancelled", transfer, before)


@transaction.atomic
def cancel(actor: User, organization: Organization, pk: uuid.UUID) -> StockTransfer:
    """Before dispatch only; what was held is given back."""
    transfer = _locked(organization, pk)
    check_scope(actor, organization, CREATE, transfer.source_warehouse_id)
    if transfer.state not in (TransferState.DRAFT, TransferState.APPROVED):
        raise InvalidState()
    before = _summary(transfer)
    reservations.release_for(actor, organization, SOURCE_DOC_TYPE, transfer.pk)
    approvals.withdraw(actor, organization, APPROVAL_TYPE, transfer.pk)
    transfer.state, transfer.updated_by = TransferState.CANCELLED, actor
    transfer.save()
    _audit(actor, "cancelled", transfer, before)
    return transfer


def _in_transit(organization: Organization, transfer: StockTransfer) -> Location:
    place = (
        warehouse_selectors.locations(organization)
        .filter(warehouse_id=transfer.destination_warehouse_id, system_type="IN_TRANSIT")
        .first()
    )
    if place is None:
        raise _refused("no_in_transit", "The destination has no in-transit location.", "গন্তব্যে পথের অবস্থান নেই।")
    return place


def _base(line: StockTransferLine) -> dict[str, Any]:
    """A posting line of this transfer line: always in the base unit, so parts add up exactly."""
    return {
        "item_id": line.item_id, "uom_id": line.item.base_uom_id, "lot_id": line.lot_id, "unit_id": line.unit_id,
        "pool_id": line.pool_id, "grade_id": line.grade_id,
    }  # fmt: skip


def _post(
    actor: User,
    transfer: StockTransfer,
    txn_type: str,
    warehouse_id: uuid.UUID,
    lines: Sequence[PostingLine],
    key: str,
    *,
    reason_code: str = "",
    remarks: str = "",
) -> PostingResult:
    request = PostingRequest(
        organization=transfer.organization,
        txn_type=txn_type,
        warehouse_id=warehouse_id,
        lines=tuple(lines),
        reason_code=reason_code,
        remarks=remarks or transfer.number,
        source_doc_type=SOURCE_DOC_TYPE,
        source_doc_id=transfer.pk,
    )
    return post_transaction(request, actor, key)


def _record(
    actor: User,
    transfer: StockTransfer,
    kind: str,
    moved: Sequence[tuple[StockTransferLine, Decimal]],
    result: PostingResult,
) -> None:
    StockTransferEvent.objects.bulk_create(
        [
            StockTransferEvent(
                organization=transfer.organization, transfer=transfer, line=line, kind=kind, qty=qty,
                transaction=result.transaction, created_by=actor, updated_by=actor,
            )
            for line, qty in moved
        ]
    )  # fmt: skip


def _state_from_history(transfer: StockTransfer) -> str:
    """What the posted history says; a dispatch that was reversed leaves a draft."""
    totals = selectors.transfer_totals(transfer)
    dispatched = sum((x["DISPATCH"] for x in totals.values()), Decimal(0))
    arrived = sum((x["RECEIVE"] for x in totals.values()), Decimal(0))
    settled = sum((x["RETURN"] + x["WRITE_OFF"] for x in totals.values()), Decimal(0))
    if not dispatched:
        if arrived or settled:
            raise InvalidState(
                "Goods of this transfer were already received; reverse that first.",
                message_bn="এই স্থানান্তরের মাল গৃহীত হয়েছে; আগে সেটি রিভার্স করুন।",
            )
        return TransferState.DRAFT
    if arrived + settled == dispatched:
        return TransferState.CLOSED if settled else TransferState.RECEIVED
    return TransferState.PARTIALLY_RECEIVED if arrived + settled else TransferState.DISPATCHED


def _move_on(actor: User | None, transfer: StockTransfer, action: str, before: dict[str, Any]) -> None:
    transfer.state, transfer.updated_by = _state_from_history(transfer), actor
    if transfer.state == TransferState.DRAFT:
        transfer.dispatched_at, transfer.approved_at, transfer.approved_by = None, None, None
        transfer.lines.update(reservation=None)
    transfer.save()
    _audit(actor, action, transfer, before)


@transaction.atomic
def dispatch(
    actor: User, organization: Organization, pk: uuid.UUID, idempotency_key: str
) -> tuple[StockTransfer, PostingResult]:
    """Everything on the transfer leaves the source (a part that cannot go is taken off the draft first)."""
    transfer = _locked(organization, pk)
    check_scope(actor, organization, DISPATCH, transfer.source_warehouse_id)
    if transfer.state not in (TransferState.DRAFT, TransferState.APPROVED):
        raise InvalidState()
    needs = settings_selectors.get(APPROVAL_SETTING, org=organization, warehouse=transfer.source_warehouse_id)
    if transfer.state == TransferState.DRAFT and needs:
        raise _refused("approval_required", "This transfer needs approval first.", "আগে অনুমোদন প্রয়োজন।", "state")
    before = _summary(transfer)
    approvals.withdraw(actor, organization, APPROVAL_TYPE, transfer.pk)
    transit = _in_transit(organization, transfer)
    statuses = {x.code: x.pk for x in selectors.statuses(organization)}
    lines = list(transfer.lines.select_related("item").order_by("line_no"))
    result = _post(
        actor,
        transfer,
        TransactionType.TRANSFER_DISPATCH,
        transfer.source_warehouse_id,
        [
            PostingLine(
                qty=x.base_qty, from_location_id=x.from_location_id, from_status_id=statuses["AVAILABLE"],
                to_location_id=transit.pk, to_status_id=statuses["IN_TRANSIT"], reservation_id=x.reservation_id,
                remarks=x.remarks, identification=Identification(x.identification_method, tuple(x.scanned_values)),
                **_base(x),
            )
            for x in lines
        ],
        idempotency_key,
    )  # fmt: skip
    if result.replayed:  # a draft again means that dispatch was reversed: the old key sends nothing
        raise InvalidState()
    _record(actor, transfer, TransferEventKind.DISPATCH, [(x, x.base_qty) for x in lines], result)
    transfer.dispatched_at = timezone.now()
    _move_on(actor, transfer, "dispatched", before)
    events.publish("transfer.dispatched", organization_id=organization.pk, transfer_id=transfer.pk)
    return transfer, result


def _parts(transfer: StockTransfer, parts: Sequence[Part]) -> list[tuple[StockTransferLine, Decimal, Part]]:
    """The lines and quantities asked for (no parts: everything still on the road), never more than that."""
    totals = selectors.transfer_totals(transfer)
    lines = {x.pk: x for x in transfer.lines.select_related("item").order_by("line_no")}
    asked = parts or [Part(pk) for pk in lines if selectors.outstanding(totals.get(pk)) > 0]
    used: dict[uuid.UUID, Decimal] = {}
    found = []
    for number, part in enumerate(asked):
        line = lines.get(part.line_id)
        if line is None:
            raise NotFoundError()
        left = selectors.outstanding(totals.get(line.pk)) - used.get(line.pk, Decimal(0))
        qty = left if part.qty is None else part.qty
        if not qty > 0 or qty > left:
            raise _refused(
                "over_received",
                f"Only {max(left, Decimal(0)):f} of {line.item.code} is still on the road.",
                f"{line.item.code} এর পথে আছে কেবল {max(left, Decimal(0)):f}।",
                f"lines[{number}].qty",
            )
        used[line.pk] = used.get(line.pk, Decimal(0)) + qty
        found.append((line, qty, part))
    if not found:
        raise InvalidState()
    return found


@transaction.atomic
def receive(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    parts: Sequence[Part],
    idempotency_key: str,
    remarks: str = "",
) -> tuple[StockTransfer, PostingResult]:
    """All or part of what is on the road arrives. A part left over stays in transit."""
    transfer = _locked(organization, pk)
    check_scope(actor, organization, RECEIVE, transfer.destination_warehouse_id)
    if transfer.state not in OPEN:
        raise InvalidState()
    before = _summary(transfer)
    approvals.withdraw(actor, organization, APPROVAL_TYPE, transfer.pk)
    transit = _in_transit(organization, transfer)
    statuses = {x.code: x for x in selectors.statuses(organization)}
    places = warehouse_selectors.locations(organization).filter(warehouse_id=transfer.destination_warehouse_id)
    moved, posting = [], []
    for number, (line, qty, part) in enumerate(_parts(transfer, parts)):
        if part.status_code not in RECEIVABLE_AS:
            raise _invalid(f"lines[{number}].status", "Receive as available or damaged.", "ব্যবহারযোগ্য বা নষ্ট।")
        status = statuses[part.status_code]
        if part.location_id:
            place = places.filter(pk=part.location_id).exclude(system_type="IN_TRANSIT").first()
            if place is None:
                raise NotFoundError()
        else:
            place = default_location(organization, transfer.destination_warehouse_id, line.item, status)
        if place is None:
            raise _invalid(f"lines[{number}].location", "Choose the location.", "অবস্থান বেছে নিন।", "required")
        moved.append((line, qty))
        posting.append(
            PostingLine(
                qty=qty, from_location_id=transit.pk, from_status_id=statuses["IN_TRANSIT"].pk,
                to_location_id=place.pk, to_status_id=status.pk, **_base(line),
            )
        )  # fmt: skip
    result = _post(
        actor, transfer, TransactionType.TRANSFER_RECEIVE, transfer.destination_warehouse_id, posting,
        idempotency_key, remarks=remarks,
    )  # fmt: skip
    if result.replayed:  # already on the transfer: recording it again would count the goods twice
        return transfer, result
    _record(actor, transfer, TransferEventKind.RECEIVE, moved, result)
    _move_on(actor, transfer, "received", before)
    payload = {"organization_id": organization.pk, "transfer_id": transfer.pk}
    events.publish("transfer.received", **payload)
    if transfer.state == TransferState.PARTIALLY_RECEIVED:
        events.publish("transfer.discrepancy", **payload)
    return transfer, result


WRITE_OFF = "WRITE_OFF"
RETURN = "RETURN"


@transaction.atomic
def resolve_discrepancy(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    action: str,
    parts: Sequence[Part],
    idempotency_key: str,
    reason_code: str = "",
    remarks: str = "",
) -> tuple[StockTransfer, PostingResult]:
    """What did not arrive: written off as lost (an adjustment) or sent back to where it left from. Decided by the
    destination, which holds it in transit."""
    transfer = _locked(organization, pk)
    check_scope(actor, organization, APPROVE, transfer.destination_warehouse_id)
    if action == WRITE_OFF:  # it takes stock off the books, so it is also an adjustment
        check_scope(actor, organization, "inventory.adjustment.post", transfer.destination_warehouse_id)
    elif action != RETURN:
        raise _invalid("action", "Write it off or return it.", "বাতিল বা ফেরত বেছে নিন।", "invalid_choice")
    if transfer.state not in OPEN:
        raise InvalidState()
    before = _summary(transfer)
    approvals.withdraw(actor, organization, APPROVAL_TYPE, transfer.pk)
    transit = _in_transit(organization, transfer)
    statuses = {x.code: x.pk for x in selectors.statuses(organization)}
    moved, posting = [], []
    for line, qty, _ in _parts(transfer, parts):
        back: dict[str, Any] = {}
        if action == RETURN:
            back = {"to_location_id": line.from_location_id, "to_status_id": statuses["AVAILABLE"]}
        moved.append((line, qty))
        posting.append(
            PostingLine(
                qty=qty, from_location_id=transit.pk, from_status_id=statuses["IN_TRANSIT"], **back, **_base(line)
            )
        )  # fmt: skip
    if action == WRITE_OFF:
        txn_type, reason = TransactionType.ADJUSTMENT, reason_code or "THEFT"
    else:
        txn_type, reason = TransactionType.TRANSFER_DISPATCH, ""
    result = _post(
        actor, transfer, txn_type, transfer.destination_warehouse_id, posting, idempotency_key,
        reason_code=reason, remarks=remarks,
    )  # fmt: skip
    if result.replayed:
        return transfer, result
    _record(actor, transfer, action, moved, result)
    _move_on(actor, transfer, "resolved", before)
    return transfer, result


def _reversed(original: InventoryTransaction, reversal: InventoryTransaction, actor: User | None) -> None:
    """Called inside the reversal: the transfer follows its history, or the reversal is refused."""
    if original.source_doc_id is None or original.state != TransactionState.REVERSED:
        return
    transfer = _locked(original.organization, original.source_doc_id)
    _move_on(actor, transfer, "reversed", _summary(transfer))


def _lock_for_reversal(original: InventoryTransaction) -> None:
    if original.source_doc_id is not None:
        _locked(original.organization, original.source_doc_id)


on_reversal(SOURCE_DOC_TYPE, _reversed, lock=_lock_for_reversal)
