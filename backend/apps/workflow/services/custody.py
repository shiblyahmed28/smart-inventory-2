"""Custody of returnable items (9.6). The register follows the ledger inside the same database transaction: an ISSUE
of a returnable item opens a record for its receiver, a RETURN closes records, a reversal undoes either. Handing to
another person and writing off what is lost are the only changes a person makes here."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.inventory import selectors as inventory
from apps.inventory.services import defaults as inventory_defaults
from apps.inventory.services import units as inventory_units
from apps.inventory.services.posting import (
    PostingLine,
    PostingRequest,
    on_posted,
    on_reversal,
    post_transaction,
)
from apps.masterdata import selectors as masterdata_selectors
from apps.masterdata import services as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts import selectors as accounts
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import InvalidState, NotFoundError, PermissionDeniedError, UnprocessableError
from core.organizations.models import Organization
from core.rbac import selectors as rbac
from core.settings_registry import selectors as settings
from core.settings_registry import services as settings_services

from ..models import (
    CustodyEvent,
    CustodyEventKind,
    CustodyRecord,
    CustodyState,
    CustodyWriteOff,
    RequisitionLine,
    WriteOffState,
)
from .design import invalid

MANAGE = "workflow.custody.manage"
CLEARANCE = "workflow.custody.clearance"
APPROVAL_TYPE = "custody_writeoff"
WRITE_OFF_DOC = "workflow.custody_writeoff"
NUMBER_TYPE = "workflow.custody_writeoff"
REQUISITION_DOC = "workflow.requisition"
ZERO = Decimal(0)
REMIND_EVERY = timedelta(days=7)


def _audit(actor: User | None, action: str, record: Any, changes: dict[str, Any]) -> None:
    audit.record(actor, f"workflow.custody.{action}", record, {"after": changes})


def _due(organization: Organization, warehouse_id: uuid.UUID, item: Any, day: datetime) -> Any:
    own = item.item_type.custody_days if item.item_type_id else None
    days = own or settings.get("workflow.custody_default_days", org=organization, warehouse=warehouse_id)
    return timezone.localdate(day) + timedelta(days=days) if days else None


def _settle(record: CustodyRecord, closed_as: str) -> None:
    """Close the record when everything is accounted for; open it again when something is out."""
    if record.outstanding > 0:
        record.state, record.closed_at = CustodyState.OPEN, None
    else:
        record.state, record.closed_at = closed_as, timezone.now()
    record.save()


# ---------------------------------------------------------------- following the ledger
def _open(txn: Any, actor: User | None) -> None:
    if txn.counterparty_id is None:
        return
    for line in inventory.transaction_lines(txn).select_related("item__item_type"):
        if not line.item.is_returnable:
            continue
        record = CustodyRecord.objects.create(
            organization=txn.organization, warehouse_id=txn.warehouse_id, party_id=txn.counterparty_id,
            item_id=line.item_id, lot_id=line.lot_id, unit_id=line.unit_id, qty=line.base_qty, issued_txn=txn,
            received_at=txn.posted_at, due_date=_due(txn.organization, txn.warehouse_id, line.item, txn.posted_at),
            created_by=actor, updated_by=actor,
        )  # fmt: skip
        _audit(actor, "opened", record, {"qty": str(record.qty), "transaction": txn.number})


def _requisition_return(record: CustodyRecord, qty: Decimal) -> None:
    """Returned goods no longer count against the entitlement of the requisition that issued them."""
    source = record.issued_txn
    if source.source_doc_type != REQUISITION_DOC or source.source_doc_id is None:
        return
    lines = RequisitionLine.objects.filter(requisition_id=source.source_doc_id, item_id=record.item_id)
    for line in lines.select_for_update().order_by("line_no"):
        room = line.issued_base_qty - line.returned_base_qty if qty > 0 else -line.returned_base_qty
        take = min(qty, room) if qty > 0 else max(qty, room)
        if take:
            line.returned_base_qty += take
            line.save(update_fields=["returned_base_qty", "updated_at"])
            qty -= take


def _close_by_return(txn: Any, actor: User | None) -> None:
    organization = txn.organization
    for line in inventory.transaction_lines(txn):
        open_rows = CustodyRecord.objects.for_org(organization).filter(state=CustodyState.OPEN, item_id=line.item_id)
        if line.unit_id:
            open_rows = open_rows.filter(unit_id=line.unit_id)  # whoever brings it back, it is back
        else:
            open_rows = open_rows.filter(party_id=txn.counterparty_id)
            if line.lot_id:
                open_rows = open_rows.filter(Q(lot_id=line.lot_id) | Q(lot_id__isnull=True))
        left = line.base_qty
        for record in open_rows.select_for_update(of=("self",)).select_related("issued_txn").order_by("id"):
            if left <= 0:
                break
            take = min(left, record.outstanding)
            left -= take
            record.returned_qty += take
            record.updated_by = actor
            _settle(record, CustodyState.RETURNED)
            CustodyEvent.objects.create(
                organization=organization, record=record, kind=CustodyEventKind.RETURN, qty=take, transaction=txn,
                created_by=actor, updated_by=actor,
            )  # fmt: skip
            _requisition_return(record, take)
            _audit(actor, "returned", record, {"qty": str(take), "transaction": txn.number})


def _undo_issue(original: Any, actor: User | None) -> None:
    rows = list(CustodyRecord.objects.for_org(original.organization).select_for_update().filter(issued_txn=original))
    if any(x.returned_qty or x.written_off_qty or x.transferred_qty for x in rows):
        raise InvalidState(
            "What this issued has since been returned or handed on.",
            message_bn="এই প্রদানের পণ্য পরে ফেরত বা হস্তান্তর হয়েছে।",
        )
    if CustodyWriteOff.objects.filter(record__in=rows, state=WriteOffState.PENDING).exists():
        raise InvalidState("A write-off is waiting for approval.", message_bn="একটি অবলোপন অনুমোদনের অপেক্ষায় আছে।")
    for record in rows:
        record.state, record.closed_at, record.updated_by = CustodyState.CANCELLED, timezone.now(), actor
        record.save()
        _audit(actor, "cancelled", record, {"transaction": original.number})


def _undo_return(original: Any, actor: User | None) -> None:
    done = CustodyEvent.objects.for_org(original.organization).filter(
        transaction=original, kind=CustodyEventKind.RETURN, undone=False
    )
    for event in done.order_by("id"):
        record = (
            CustodyRecord.objects.select_for_update(of=("self",)).select_related("issued_txn").get(pk=event.record_id)
        )
        record.returned_qty -= event.qty
        record.updated_by = actor
        _settle(record, CustodyState.RETURNED)
        _requisition_return(record, -event.qty)
        event.undone = True
        event.save(update_fields=["undone", "updated_at"])
        _audit(actor, "return_reversed", record, {"qty": str(event.qty)})


def _follow(txn: Any, original: Any, actor: User | None) -> None:
    if txn.source_doc_type == WRITE_OFF_DOC:
        return
    if original is not None:
        if original.txn_type == "ISSUE":
            _undo_issue(original, actor)
        elif original.txn_type == "RETURN":
            _undo_return(original, actor)
    elif txn.txn_type == "ISSUE":
        _open(txn, actor)
    elif txn.txn_type == "RETURN":
        _close_by_return(txn, actor)


def _no_undo(original: Any, reversal: Any, actor: User | None) -> None:
    raise InvalidState("A write-off is not reversed here.", message_bn="অবলোপন এখান থেকে বাতিল করা যায় না।")


on_posted(_follow)
on_reversal(WRITE_OFF_DOC, _no_undo)


# ---------------------------------------------------------------- what a person does
def _locked(actor: User, organization: Organization, pk: uuid.UUID) -> CustodyRecord:
    scope = rbac.effective_scope(actor, organization, MANAGE)
    if not scope.granted:
        raise PermissionDeniedError()
    record = (
        CustodyRecord.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("issued_txn", "item")
        .filter(pk=pk)
        .first()
    )
    if record is None or not scope.includes_warehouse(record.warehouse_id):
        raise NotFoundError()
    return record


def _free(record: CustodyRecord) -> Decimal:
    """Outstanding and not already asked to be written off."""
    waiting = record.write_offs.filter(state=WriteOffState.PENDING)
    return record.outstanding - sum((x.qty for x in waiting), ZERO)


def _amount(record: CustodyRecord, qty: Decimal | None) -> Decimal:
    if record.state != CustodyState.OPEN:
        raise InvalidState()
    free = _free(record)
    qty = free if qty is None else qty
    if not 0 < qty <= free or (record.unit_id and qty != 1):
        raise invalid(
            "qty", "More than the holder has, or nothing.", "ধারকের কাছে যা আছে তার বেশি, অথবা শূন্য।", "out_of_range"
        )
    return qty


@transaction.atomic
def hand_over(
    actor: User, organization: Organization, pk: uuid.UUID, employee_id: uuid.UUID | None,
    party_id: uuid.UUID | None, qty: Decimal | None = None,
) -> CustodyRecord:  # fmt: skip
    """To another person, at once; the record says from whom."""
    unit_id = CustodyRecord.objects.for_org(organization).filter(pk=pk).values_list("unit_id", flat=True).first()
    if unit_id:  # the unit before the record, as posting does
        inventory_units.lock_unit(organization.pk, unit_id)
    record = _locked(actor, organization, pk)
    qty = _amount(record, qty)
    if bool(employee_id) == bool(party_id):
        raise invalid("employee", "Name one new holder.", "একজন নতুন ধারক বেছে নিন।", "required")
    party: Any
    if employee_id:
        employee = accounts.employees_of(organization).filter(pk=employee_id, is_active=True).first()
        if employee is None:
            raise NotFoundError()
        party = masterdata.party_for(employee, organization=organization, actor=actor)
    else:
        assert party_id is not None
        found = masterdata_selectors.parties(organization).filter(pk=party_id, is_active=True).first()
        if found is None:
            raise NotFoundError()
        party = found
    if party.pk == record.party_id:
        raise invalid("employee", "They already hold it.", "পণ্যটি তাঁর কাছেই আছে।")
    new = CustodyRecord.objects.create(
        organization=organization, warehouse_id=record.warehouse_id, party=party, item_id=record.item_id,
        lot_id=record.lot_id, unit_id=record.unit_id, qty=qty, issued_txn=record.issued_txn,
        received_at=timezone.now(), due_date=record.due_date, created_by=actor, updated_by=actor,
    )  # fmt: skip
    if record.unit_id:
        inventory_units.set_custodian(actor, organization.pk, record.unit_id, party.pk)
    record.transferred_qty += qty
    record.updated_by = actor
    _settle(record, CustodyState.TRANSFERRED)
    CustodyEvent.objects.create(
        organization=organization, record=record, kind=CustodyEventKind.TRANSFER, qty=qty, to_record=new,
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _audit(actor, "handed_over", record, {"qty": str(qty), "to": str(party.pk)})
    return new


@transaction.atomic
def ask_write_off(
    actor: User, organization: Organization, pk: uuid.UUID, reason: str, qty: Decimal | None = None
) -> CustodyWriteOff:
    """A lost thing is written off only with approval (the engine; D-083)."""
    from . import engine

    record = _locked(actor, organization, pk)
    qty = _amount(record, qty)
    if not reason.strip():
        raise invalid("reason", "Say what happened.", "কী হয়েছে তা লিখুন।", "required")
    number = settings_services.next_number(
        organization, NUMBER_TYPE, timezone.localdate(), default_prefix="CWO", warehouse_id=record.warehouse_id
    )
    wanted = CustodyWriteOff.objects.create(
        organization=organization, number=number, record=record, qty=qty, reason=reason.strip()[:500],
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _audit(actor, "write_off_asked", record, {"qty": str(qty), "number": number})
    engine.start(actor, organization, APPROVAL_TYPE, wanted.pk)
    return CustodyWriteOff.objects.get(pk=wanted.pk)


# ---------------------------------------------------------------- what the approval engine calls
def _write_off(organization: Organization, pk: uuid.UUID) -> CustodyWriteOff:
    return (
        CustodyWriteOff.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("record__issued_txn", "record__item__base_uom")
        .get(pk=pk)
    )


def approved(actor: User | None, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    """The ledger records the loss: the thing comes back on paper into quarantine and is adjusted out as LOST."""
    wanted = _write_off(organization, pk)
    record = CustodyRecord.objects.get(pk=wanted.record_id)  # locked after posting: see below
    place = (
        warehouses.locations(organization).filter(warehouse_id=record.warehouse_id, system_type="QUARANTINE").first()
    )
    if place is None:
        raise UnprocessableError(
            "This warehouse has no quarantine place.", message_bn="এই গুদামে কোয়ারেন্টাইন স্থান নেই।",
            code="location_not_postable",
        )  # fmt: skip
    status = {x.code: x.pk for x in inventory.statuses(organization)}["QUARANTINED"]
    inventory_defaults.ensure_default_reasons(organization)  # LOST, for organizations set up before 9.6
    item = wanted.record.item
    # it comes back into the pool and grade it was issued from, which the item is known to be allowed in
    issued = next(
        x
        for x in inventory.transaction_lines(record.issued_txn)
        if (x.item_id, x.lot_id, x.unit_id) == (item.pk, record.lot_id, record.unit_id)
    )

    def moved(**side: Any) -> PostingLine:
        return PostingLine(
            item_id=item.pk, qty=wanted.qty, uom_id=item.base_uom_id, lot_id=record.lot_id, unit_id=record.unit_id,
            remarks=wanted.number, pool_id=issued.pool_id, grade_id=issued.grade_id, **side,
        )  # fmt: skip

    def post(txn_type: str, line: PostingLine, key: str, **more: Any) -> Any:
        request = PostingRequest(
            organization=organization, txn_type=txn_type, warehouse_id=record.warehouse_id, lines=(line,),
            remarks=f"{wanted.number}: {wanted.reason}"[:500], source_doc_type=WRITE_OFF_DOC,
            source_doc_id=wanted.pk, **more,
        )  # fmt: skip
        return post_transaction(request, actor, f"custody-{wanted.pk}-{wanted.version}-{key}").transaction

    post("RETURN", moved(to_location_id=place.pk, to_status_id=status), "in",
         counterparty_id=record.party_id)  # fmt: skip
    lost = post("ADJUSTMENT", moved(from_location_id=place.pk, from_status_id=status), "out",
                reason_code="LOST")  # fmt: skip
    # Posting locks units and balances before the register follows it, so the record is locked only now.
    record = CustodyRecord.objects.select_for_update(of=("self",)).get(pk=record.pk)
    if record.outstanding < wanted.qty:
        raise InvalidState("It is no longer with the holder.", message_bn="পণ্যটি আর ধারকের কাছে নেই।")
    _record_loss(record, wanted.qty, lost, actor)
    inside = [x.unit_id for x in inventory.transaction_lines(lost) if x.unit_id and x.unit_id != record.unit_id]
    # what a written-off container held left the books with it
    held = CustodyRecord.objects.for_org(organization).filter(state=CustodyState.OPEN, unit_id__in=inside)
    for child in held.select_for_update(of=("self",)).order_by("id"):
        _record_loss(child, child.outstanding, lost, actor)
    wanted.state, wanted.updated_by = WriteOffState.APPROVED, actor
    wanted.save()


def _record_loss(record: CustodyRecord, qty: Decimal, lost: Any, actor: User | None) -> None:
    record.written_off_qty += qty
    record.updated_by = actor
    _settle(record, CustodyState.WRITTEN_OFF)
    CustodyEvent.objects.create(
        organization=record.organization, record=record, kind=CustodyEventKind.WRITE_OFF, qty=qty, transaction=lost,
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _audit(actor, "written_off", record, {"qty": str(qty), "transaction": lost.number})


def rejected(actor: User | None, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    """Also what "return" means here: there is no draft to send back to."""
    wanted = _write_off(organization, pk)
    wanted.state, wanted.updated_by = WriteOffState.REJECTED, actor
    wanted.save()
    _audit(actor, "write_off_refused", wanted.record, {"number": wanted.number, "comment": comment[:500]})


# ---------------------------------------------------------------- time passing
def notify_overdue(today: Any = None, now: datetime | None = None) -> int:
    """Tell holder and store about what is past its date, again every week while it stays out."""
    now = now or timezone.now()
    today = today or timezone.localdate(now)
    due = CustodyRecord.objects.filter(state=CustodyState.OPEN, due_date__lt=today).filter(
        Q(notified_at__isnull=True) | Q(notified_at__lt=now - REMIND_EVERY)
    )
    done = 0
    for pk, organization_id, seen in list(due.values_list("pk", "organization_id", "notified_at")):
        with transaction.atomic():
            # claimed only if nobody else has told them since it was read
            if CustodyRecord.objects.filter(pk=pk, notified_at=seen).update(notified_at=now):
                events.publish("custody.overdue", organization_id=organization_id, record_id=pk)
                done += 1
    return done
