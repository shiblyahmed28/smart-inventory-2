"""What happens to an approved requisition (9.4): the stock is held, the store issues against it (only here, only
through the posting service), the requester collects and confirms, and what is never collected is let go.

Every step locks the requisition first, so two people can never issue the same approved quantity."""

from __future__ import annotations

import secrets
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.inventory import selectors as inventory
from apps.inventory.services import reservations
from apps.inventory.services.posting import (
    Identification,
    PostingLine,
    PostingRequest,
    on_reversal,
    post_transaction,
)
from apps.masterdata import services as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import (
    InvalidState,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
)
from core.files import selectors as files
from core.organizations.models import Organization
from core.rbac import selectors as rbac
from core.settings_registry import selectors as settings

from ..models import (
    CollectionSlot,
    HandoverMethod,
    Requisition,
    RequisitionIssue,
    RequisitionLine,
    RequisitionState,
)
from .design import invalid

ISSUE = "workflow.requisition.issue"
SOURCE_DOC_TYPE = "workflow.requisition"
OPEN = (RequisitionState.APPROVED, RequisitionState.PARTIALLY_ISSUED)
CODE_MINUTES = 30
CODE_ATTEMPTS = 5
ZERO = Decimal(0)


@dataclass(frozen=True)
class Pick:
    """What the store keeper took, in the item's base unit."""

    line_id: uuid.UUID
    location_id: uuid.UUID
    qty: Decimal
    lot_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    method: str = "MANUAL"
    scanned: tuple[str, ...] = ()
    pool_id: uuid.UUID | None = None  # None: the unit's own, else the default (CR-101)
    grade_id: uuid.UUID | None = None


def _refused(code: str, en: str, bn: str, field: str = "") -> UnprocessableError:
    details: list[dict[str, object]] | None = [{"field": field, "code": code, "message": en}] if field else None
    return UnprocessableError(en, message_bn=bn, code=code, details=details)


def _audit(actor: User | None, action: str, requisition: Requisition, changes: dict[str, Any]) -> None:
    audit.record(actor, f"workflow.requisition.{action}", requisition, {"after": changes})


def _announce(event: str, requisition: Requisition, **more: Any) -> None:
    events.publish(
        f"requisition.{event}", organization_id=requisition.organization_id, requisition_id=requisition.pk, **more
    )


def _lines(requisition: Requisition) -> list[RequisitionLine]:
    return list(requisition.lines.select_related("item__base_uom").order_by("line_no"))


# ---------------------------------------------------------------- holding the stock
def held(organization: Organization, requisition: Requisition) -> list[Any]:
    """The requisition's active reservations."""
    return list(
        inventory.reservations(organization, None, {})
        .filter(source_doc_type=SOURCE_DOC_TYPE, source_doc_id=requisition.pk, state="ACTIVE")
        .order_by("id")
    )


def _free(organization: Organization, requisition: Requisition, lines: Sequence[RequisitionLine]) -> list[list[Any]]:
    """For each line what could still be held for it: [(balance, quantity)], never the same stock twice."""
    have: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for row in held(organization, requisition):
        have[row.item_id] += row.qty - row.used
    stock = inventory.free_stock(organization, requisition.warehouse_id, [x.item_id for x in lines])
    left = [x.qty for x in stock]
    found: list[list[Any]] = []
    for line in lines:
        covered = min(have[line.item_id], line.approved_base_qty - line.issued_base_qty)
        have[line.item_id] -= covered
        wanted = line.approved_base_qty - line.issued_base_qty - covered
        takes = []
        for number, balance in enumerate(stock):
            if wanted <= 0:
                break
            if balance.item_id != line.item_id or left[number] <= 0:
                continue
            take = min(wanted, left[number])
            if balance.unit_id is not None:  # a serialized unit is held whole or not at all
                if take < 1:
                    continue
                take = Decimal(1)
            left[number] -= take
            wanted -= take
            takes.append((balance, take))
        found.append(takes)
    return found


def _hold(actor: User | None, organization: Organization, requisition: Requisition) -> Decimal:
    """Reserve what is still owed and free. Returns how much was newly held."""
    lines = _lines(requisition)
    holds = [
        reservations.Hold(b.location_id, b.item_id, qty, b.lot_id, b.unit_id, pool_id=b.pool_id, grade_id=b.grade_id)
        for takes in _free(organization, requisition, lines)
        for b, qty in takes
    ]
    if holds:
        reservations.reserve(
            actor, organization, holds, source_doc_type=SOURCE_DOC_TYPE, source_doc_id=requisition.pk,
            remarks=requisition.number,
        )  # fmt: skip
    return sum((x.qty for x in holds), ZERO)


def _release(actor: User | None, organization: Organization, requisition: Requisition) -> None:
    reservations.release_for(actor, organization, SOURCE_DOC_TYPE, requisition.pk)


def on_approval(actor: User | None, organization: Organization, requisition: Requisition) -> None:
    """Called inside the approval. PARTIAL: what cannot be held now is not approved (unless nothing at all can, then
    the request waits). WAIT: everything is approved and the rest is held when stock arrives."""
    lines = _lines(requisition)
    shortage = settings.get("workflow.reservation_shortage", org=organization, warehouse=requisition.warehouse_id)
    if shortage == "PARTIAL":
        takes = _free(organization, requisition, lines)
        possible = [sum((q for _, q in x), ZERO) for x in takes]
        if any(possible):
            for line, qty in zip(lines, possible, strict=True):
                line.approved_base_qty = qty
    RequisitionLine.objects.bulk_update(lines, ["approved_base_qty"])
    _hold(actor, organization, requisition)
    requisition.expires_at = _expiry(organization, requisition)
    requisition.save(update_fields=["expires_at", "updated_at"])


def _expiry(organization: Organization, requisition: Requisition) -> datetime | None:
    days = settings.get("workflow.reservation_expiry_days", org=organization, warehouse=requisition.warehouse_id)
    return timezone.now() + timedelta(days=days) if days else None


def release_all(actor: User | None, organization: Organization, requisition: Requisition) -> None:
    """For a cancelled requisition (the caller holds its lock)."""
    _release(actor, organization, requisition)


# ---------------------------------------------------------------- the store
def _locked(actor: User, organization: Organization, pk: uuid.UUID) -> Requisition:
    """For who issues at this store: locked. 404 when they may not see it, 403 without the right."""
    from .. import selectors

    if not selectors.requisitions(actor, organization).filter(pk=pk).exists():
        raise NotFoundError()
    requisition = Requisition.objects.select_for_update().get(pk=pk)
    scope = rbac.effective_scope(actor, organization, ISSUE)
    if not scope.granted:
        raise PermissionDeniedError()
    if not scope.includes_warehouse(requisition.warehouse_id):
        raise NotFoundError()
    return requisition


@transaction.atomic
def hold_again(actor: User, organization: Organization, pk: uuid.UUID) -> Requisition:
    """Reserve what is still owed, for a request that waits for stock."""
    requisition = _locked(actor, organization, pk)
    if requisition.state not in OPEN:
        raise InvalidState()
    added = _hold(actor, organization, requisition)
    if added:
        _audit(actor, "held", requisition, {"qty": str(added)})
    return requisition


def _default_picks(organization: Organization, requisition: Requisition) -> list[Pick]:
    """Everything that is held, line by line."""
    rows = held(organization, requisition)
    left = [x.qty - x.used for x in rows]
    picks = []
    for line in _lines(requisition):
        wanted = line.approved_base_qty - line.issued_base_qty
        for number, row in enumerate(rows):
            if wanted <= 0:
                break
            if row.item_id != line.item_id or left[number] <= 0:
                continue
            take = min(wanted, left[number])
            left[number] -= take
            wanted -= take
            picks.append(
                Pick(
                    line.pk, row.location_id, take, row.lot_id, row.unit_id, pool_id=row.pool_id, grade_id=row.grade_id
                )
            )
    return picks


@transaction.atomic
def issue(
    actor: User, organization: Organization, pk: uuid.UUID, picks: Sequence[Pick] | None, idempotency_key: str
) -> RequisitionIssue:
    """Hand goods over: the hold is exchanged for one on exactly what was picked, the ISSUE consumes it, and what is
    still owed is held again. Never more than approved."""
    requisition = _locked(actor, organization, pk)
    if requisition.state not in OPEN:
        raise InvalidState()
    picks = list(picks) if picks else _default_picks(organization, requisition)
    if not picks:
        raise _refused("insufficient_stock", "There is no stock to issue.", "ইস্যু করার মতো মজুত নেই।")
    lines = {x.pk: x for x in _lines(requisition)}
    asked: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for number, pick in enumerate(picks):
        line = lines.get(pick.line_id)
        if line is None:
            raise NotFoundError()
        if not pick.qty > 0:
            raise invalid(f"picks[{number}].qty", "The quantity is above zero.", "পরিমাণ শূন্যের বেশি।")
        asked[line.pk] += pick.qty
        if asked[line.pk] > line.approved_base_qty - line.issued_base_qty:
            raise _refused(
                "over_issued",
                f"More than is approved for {line.item.code}.",
                f"{line.item.code} এর অনুমোদিত পরিমাণের বেশি।",
                f"picks[{number}].qty",
            )
    for pick in picks:  # before anything is held: what lies in another store is not this request's business
        location = warehouses.locations(organization).filter(pk=pick.location_id).first()
        if location is None or location.warehouse_id != requisition.warehouse_id:
            raise NotFoundError()
    _release(actor, organization, requisition)
    made = reservations.reserve(
        actor,
        organization,
        [
            reservations.Hold(
                p.location_id,
                lines[p.line_id].item_id,
                p.qty,
                p.lot_id,
                p.unit_id,
                pool_id=p.pool_id,
                grade_id=p.grade_id,
            )
            for p in picks
        ],
        source_doc_type=SOURCE_DOC_TYPE,
        source_doc_id=requisition.pk,
        remarks=requisition.number,
    )
    available = next(x for x in inventory.statuses(organization) if x.code == "AVAILABLE")
    receiver = masterdata.party_for(
        requisition.employee or requisition.requester, organization=organization, actor=actor
    )
    request = PostingRequest(
        organization=organization,
        txn_type="ISSUE",
        warehouse_id=requisition.warehouse_id,
        lines=tuple(
            PostingLine(
                item_id=lines[p.line_id].item_id, qty=p.qty, uom_id=lines[p.line_id].item.base_uom_id,
                from_location_id=p.location_id, from_status_id=available.pk, lot_id=p.lot_id, unit_id=p.unit_id,
                reservation_id=row.pk, identification=Identification(p.method, p.scanned),
                pool_id=row.pool_id, grade_id=row.grade_id,
            )
            for p, row in zip(picks, made, strict=True)
        ),
        counterparty_id=receiver.pk,
        remarks=requisition.number,
        source_doc_type=SOURCE_DOC_TYPE,
        source_doc_id=requisition.pk,
    )  # fmt: skip
    result = post_transaction(request, actor, idempotency_key)
    if result.replayed:  # that issue was reversed: the old key hands nothing over
        raise InvalidState()
    now = timezone.now()
    for line_id, qty in asked.items():
        line = lines[line_id]
        line.issued_base_qty += qty
        line.last_issued_at = now
        line.save(update_fields=["issued_base_qty", "last_issued_at", "updated_at"])
    row = RequisitionIssue.objects.create(
        organization=organization, requisition=requisition, transaction=result.transaction, issued_by=actor,
        picks=[
            {
                "line": str(p.line_id), "location": str(p.location_id), "lot": str(p.lot_id) if p.lot_id else None,
                "unit": str(p.unit_id) if p.unit_id else None, "qty": str(p.qty),
            }
            for p in picks
        ],
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    done = all(x.issued_base_qty >= x.approved_base_qty for x in lines.values())
    requisition.state = RequisitionState.COMPLETED if done else RequisitionState.PARTIALLY_ISSUED
    requisition.updated_by = actor
    requisition.save()
    if not done:
        _hold(actor, organization, requisition)
    _audit(actor, "issued", requisition, {"transaction": result.transaction.number, "state": requisition.state})
    _announce("issued", requisition)
    return row


def _reversed(original: Any, reversal: Any, actor: User | None) -> None:
    """An issue was undone: the quantities are owed again and held again. Runs inside the reversal."""
    requisition = Requisition.objects.select_for_update().get(pk=original.source_doc_id)
    row = requisition.issues.filter(transaction_id=original.pk, reversed_at__isnull=True).first()
    if row is None:
        return
    back: dict[str, Decimal] = defaultdict(Decimal)
    for pick in row.picks:
        back[pick["line"]] += Decimal(pick["qty"])
    for line in requisition.lines.all():
        if str(line.pk) in back:
            line.issued_base_qty -= back[str(line.pk)]
            line.save(update_fields=["issued_base_qty", "updated_at"])
    row.reversed_at, row.updated_by = timezone.now(), actor
    row.save(update_fields=["reversed_at", "updated_by", "updated_at"])
    if requisition.state in (RequisitionState.COMPLETED, *OPEN):
        still = any(x.issued_base_qty > 0 for x in requisition.lines.all())
        requisition.state = RequisitionState.PARTIALLY_ISSUED if still else RequisitionState.APPROVED
        requisition.updated_by = actor
        requisition.expires_at = _expiry(requisition.organization, requisition)  # time to collect it again
        requisition.save()
        _hold(actor, requisition.organization, requisition)
    _audit(actor, "issue_reversed", requisition, {"transaction": reversal.number, "state": requisition.state})


def _lock_for_reversal(original: Any) -> None:
    """The requisition first, as issuing takes it: then the reversal cannot deadlock with another issue of it."""
    Requisition.objects.select_for_update().filter(pk=original.source_doc_id).first()


on_reversal(SOURCE_DOC_TYPE, _reversed, lock=_lock_for_reversal)


# ---------------------------------------------------------------- handover
def _digest(requisition: Requisition, code: str) -> str:
    return salted_hmac("workflow.handover", f"{requisition.pk}:{code}", algorithm="sha256").hexdigest()


def _unconfirmed(requisition: Requisition) -> Any:
    return requisition.issues.filter(confirmed_at__isnull=True, reversed_at__isnull=True)


@transaction.atomic
def send_code(actor: User, organization: Organization, pk: uuid.UUID) -> datetime:
    """A new one-time code to the requester, and only to them. The store never sees it."""
    requisition = _locked(actor, organization, pk)
    if not _unconfirmed(requisition).exists():
        raise InvalidState()
    code = f"{secrets.randbelow(1_000_000):06d}"
    requisition.code_digest = _digest(requisition, code)
    requisition.code_expires_at = timezone.now() + timedelta(minutes=CODE_MINUTES)
    requisition.code_attempts = 0
    requisition.save(update_fields=["code_digest", "code_expires_at", "code_attempts", "updated_at"])
    _audit(actor, "handover_code_sent", requisition, {})
    _announce("handover_code", requisition, code=code)
    return requisition.code_expires_at


def _confirm(actor: User, requisition: Requisition, method: str, attachment: uuid.UUID | None = None) -> None:
    now = timezone.now()
    count = _unconfirmed(requisition).update(
        confirmed_at=now, confirmed_by=actor, method=method, attachment_id_ref=attachment, updated_by=actor,
        updated_at=now,
    )  # fmt: skip
    requisition.code_digest, requisition.code_expires_at = "", None
    requisition.save(update_fields=["code_digest", "code_expires_at", "updated_at"])
    _audit(actor, "handover_confirmed", requisition, {"method": method, "issues": count})


def confirm_handover(
    actor: User, organization: Organization, pk: uuid.UUID, code: str = "", attachment: uuid.UUID | None = None
) -> Requisition:
    """By the requester themselves, or by the store with the requester's code or a signature/photo attached to the
    requisition. A wrong code is counted and audited even though the request fails."""
    from .. import selectors

    with transaction.atomic():
        if not selectors.requisitions(actor, organization).filter(pk=pk).exists():
            raise NotFoundError()
        requisition = Requisition.objects.select_for_update().get(pk=pk)
        own = requisition.requester_id == actor.pk
        if not own:
            _locked(actor, organization, pk)
        if not _unconfirmed(requisition).exists():
            raise InvalidState()
        if own and not code and attachment is None:
            _confirm(actor, requisition, HandoverMethod.REQUESTER)
            return requisition
        if attachment is not None:
            found = files.attachments_of(actor, organization, SOURCE_DOC_TYPE, requisition.pk)
            since = _unconfirmed(requisition).order_by("created_at").values_list("created_at", flat=True)[0]
            if attachment not in {x.pk for x in found if x.created_at >= since}:  # signed for this handover
                raise NotFoundError()
            _confirm(actor, requisition, HandoverMethod.ATTACHMENT, attachment)
            return requisition
        usable = (
            requisition.code_digest
            and requisition.code_expires_at is not None
            and requisition.code_expires_at > timezone.now()
            and requisition.code_attempts < CODE_ATTEMPTS
        )
        if usable and constant_time_compare(requisition.code_digest, _digest(requisition, code)):
            _confirm(actor, requisition, HandoverMethod.CODE)
            return requisition
        if usable:
            requisition.code_attempts += 1
            requisition.save(update_fields=["code_attempts", "updated_at"])
        _audit(actor, "handover_code_wrong", requisition, {"attempts": requisition.code_attempts})
    # raised after the block so that the count and the audit entry stay
    raise _refused(
        "wrong_code",
        "The code is wrong or no longer valid. Send a new one.",
        "কোডটি ভুল অথবা আর কার্যকর নয়। নতুন কোড পাঠান।",
        "code",
    )


# ---------------------------------------------------------------- collection times
def _store_scope(actor: User, organization: Organization, warehouse_id: uuid.UUID) -> None:
    scope = rbac.effective_scope(actor, organization, ISSUE)
    if not scope.granted:
        raise PermissionDeniedError()
    if not warehouses.warehouses(organization).filter(pk=warehouse_id).exists() or not scope.includes_warehouse(
        warehouse_id
    ):
        raise NotFoundError()


@transaction.atomic
def create_slot(
    actor: User, organization: Organization, warehouse_id: uuid.UUID, starts_at: datetime, ends_at: datetime,
    capacity: int = 1, note: str = "",
) -> CollectionSlot:  # fmt: skip
    _store_scope(actor, organization, warehouse_id)
    if ends_at <= starts_at:
        raise invalid("ends_at", "The end is after the start.", "শেষ সময় শুরুর পরে হবে।")
    if ends_at <= timezone.now():
        raise invalid("ends_at", "This time is already past.", "সময়টি পার হয়ে গেছে।")
    slot = CollectionSlot.objects.create(
        organization=organization, warehouse_id=warehouse_id, starts_at=starts_at, ends_at=ends_at,
        capacity=capacity, note=note, created_by=actor, updated_by=actor,
    )  # fmt: skip
    audit.record(actor, "workflow.collection_slot.created", slot, {"after": {"starts_at": starts_at.isoformat()}})
    return slot


@transaction.atomic
def remove_slot(actor: User, organization: Organization, pk: uuid.UUID) -> CollectionSlot:
    """Whoever had chosen it has to choose again."""
    slot = CollectionSlot.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if slot is None:
        raise NotFoundError()
    _store_scope(actor, organization, slot.warehouse_id)
    if not slot.is_active:
        raise InvalidState()
    Requisition.objects.for_org(organization).filter(slot=slot, state__in=OPEN).update(slot=None, reminded_at=None)
    slot.deactivate(actor)
    audit.record(actor, "workflow.collection_slot.deactivated", slot, {})
    return slot


@transaction.atomic
def choose_slot(actor: User, organization: Organization, pk: uuid.UUID, slot_id: uuid.UUID) -> Requisition:
    """The requester (or the store for them) picks when to collect."""
    from .. import selectors

    if not selectors.requisitions(actor, organization).filter(pk=pk).exists():
        raise NotFoundError()
    requisition = Requisition.objects.select_for_update().get(pk=pk)
    if requisition.requester_id != actor.pk:
        _locked(actor, organization, pk)
    if requisition.state not in OPEN:
        raise InvalidState()
    slot = (
        CollectionSlot.objects.for_org(organization)
        .select_for_update()
        .filter(pk=slot_id, warehouse_id=requisition.warehouse_id, is_active=True)
        .first()
    )
    if slot is None:
        raise NotFoundError()
    if slot.ends_at <= timezone.now():
        raise invalid("slot", "This time is already past.", "সময়টি পার হয়ে গেছে।")
    taken = Requisition.objects.for_org(organization).filter(slot=slot, state__in=OPEN).exclude(pk=pk).count()
    if taken >= slot.capacity:
        raise _refused("slot_full", "This time is full.", "এই সময়ে আর জায়গা নেই।", "slot")
    requisition.slot, requisition.reminded_at, requisition.updated_by = slot, None, actor
    requisition.save()
    _audit(actor, "slot_chosen", requisition, {"slot": slot.starts_at.isoformat()})
    return requisition


# ---------------------------------------------------------------- time passing (tasks)
def expire_due(now: datetime | None = None) -> int:
    """Let go of what was not collected in time, one transaction each."""
    now = now or timezone.now()
    due = Requisition.objects.filter(state__in=OPEN, expires_at__lt=now, organization__is_active=True)
    done = 0
    for pk in list(due.values_list("pk", flat=True)):
        with transaction.atomic():
            requisition = (
                Requisition.objects.select_for_update(of=("self",))
                .select_related("organization")
                .filter(pk=pk, state__in=OPEN, expires_at__lt=now)
                .first()
            )
            if requisition is None:
                continue
            _release(None, requisition.organization, requisition)
            requisition.state = RequisitionState.EXPIRED
            requisition.save()
            _audit(None, "expired", requisition, {"state": requisition.state})
            _announce("expired", requisition)
            done += 1
    return done


def _short(requisition: Requisition) -> bool:
    """Something owed is not held yet."""
    owed = sum((x.approved_base_qty - x.issued_base_qty for x in _lines(requisition)), ZERO)
    return owed > sum((x.qty - x.used for x in held(requisition.organization, requisition)), ZERO)


def hold_waiting() -> int:
    """Stock may have arrived for requests that wait for it: oldest first."""
    done = 0
    waiting = Requisition.objects.filter(state__in=OPEN, organization__is_active=True).order_by("decided_at")
    for pk in list(waiting.values_list("pk", flat=True)):
        with transaction.atomic():
            requisition = (
                Requisition.objects.select_for_update(of=("self",))
                .select_related("organization")
                .filter(pk=pk, state__in=OPEN)
                .first()
            )
            if requisition is None or not _short(requisition):
                continue
            if _hold(None, requisition.organization, requisition):
                done += 1
    return done


def remind_collections(now: datetime | None = None) -> int:
    now = now or timezone.now()
    due = Requisition.objects.filter(
        state__in=OPEN, reminded_at__isnull=True, slot__starts_at__gt=now,
        slot__starts_at__lt=now + timedelta(hours=168),
    ).select_related("organization", "slot")  # fmt: skip
    done = 0
    for requisition in list(due):
        hours = settings.get(
            "workflow.collection_reminder_hours", org=requisition.organization, warehouse=requisition.warehouse_id
        )
        assert requisition.slot is not None
        if not hours or requisition.slot.starts_at > now + timedelta(hours=hours):
            continue
        with transaction.atomic():
            claimed = Requisition.objects.filter(pk=requisition.pk, reminded_at__isnull=True).update(reminded_at=now)
            if claimed:
                _announce("collection_reminder", requisition)
                done += 1
    return done
