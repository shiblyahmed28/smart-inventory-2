"""Requisitions (9.3): written by the person who needs the items, sent through the approval engine.

State changes happen here (submit, cancel, the engine's answers) and in `fulfilment.py` (issue, expiry)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.masterdata import selectors as masterdata_selectors
from apps.masterdata import services as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts import selectors as accounts
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import InvalidState, NotFoundError, PermissionDeniedError, UnprocessableError
from core.organizations import selectors as org_selectors
from core.organizations.models import Organization
from core.rbac import selectors as rbac
from core.settings_registry import services as settings_services

from ..models import EntitlementMode, Requisition, RequisitionLine, RequisitionState
from . import engine, entitlements, fulfilment
from .design import invalid

DOC_TYPE = "workflow.requisition"
APPROVAL_TYPE = "requisition"
CREATE = "workflow.requisition.create"
HEADER_FIELDS = ("priority", "required_by", "purpose", "remarks")
MAX_LINES = 100
MAX_QTY = Decimal("999999999999")


@dataclass(frozen=True)
class AskedLine:
    item_id: uuid.UUID
    qty: Decimal
    uom_id: uuid.UUID | None = None  # None: the item's issue unit
    purpose: str = ""


def _summary(requisition: Requisition) -> dict[str, Any]:
    return {
        "state": requisition.state,
        "warehouse": str(requisition.warehouse_id),
        "priority": requisition.priority,
        "lines": [[str(x.item_id), str(x.qty)] for x in requisition.lines.order_by("line_no")],
    }


def _audit(actor: User | None, action: str, requisition: Requisition, before: dict[str, Any]) -> None:
    after = _summary(requisition)
    changes = {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}
    audit.record(actor, f"workflow.requisition.{action}", requisition, changes)


def _announce(event: str, requisition: Requisition, comment: str = "") -> None:
    events.publish(
        f"requisition.{event}",
        organization_id=requisition.organization_id,
        requisition_id=requisition.pk,
        comment=comment,
    )


def _org_unit(actor: User, organization: Organization, wanted: uuid.UUID | None, own: uuid.UUID | None) -> Any:
    """The unit the request is for: one's own, or one that one's right to request reaches."""
    pk = wanted or own
    if pk is None:
        return None
    unit = org_selectors.org_units(organization).filter(pk=pk).first()
    scope = rbac.effective_scope(actor, organization, CREATE)
    if unit is None or (unit.pk != own and not scope.includes_unit(unit.pk)):
        raise NotFoundError()
    return unit


def _write_lines(actor: User, organization: Organization, requisition: Requisition, lines: Sequence[AskedLine]) -> None:
    if not 1 <= len(lines) <= MAX_LINES:
        raise invalid("lines", f"A requisition has 1 to {MAX_LINES} lines.", "লাইন সংখ্যা সঠিক নয়।", "out_of_range")
    items = {
        x.pk: x
        for x in masterdata_selectors.items(organization)
        .filter(pk__in={x.item_id for x in lines})
        .select_related("base_uom", "issue_uom")
    }
    wanted = {x.uom_id for x in lines if x.uom_id}
    uoms = {x.pk: x for x in masterdata_selectors.uoms(organization).filter(pk__in=wanted)}
    rows = []
    for number, line in enumerate(lines):
        field = f"lines[{number}]"
        item = items.get(line.item_id)
        if item is None or (line.uom_id and line.uom_id not in uoms):
            raise NotFoundError()
        if not item.is_active:
            raise invalid(f"{field}.item", "This item is deactivated.", "পণ্যটি নিষ্ক্রিয়।", "inactive")
        if not 0 < line.qty <= MAX_QTY:
            raise invalid(f"{field}.qty", "The quantity is out of range.", "পরিমাণ সীমার বাইরে।", "out_of_range")
        uom = uoms[line.uom_id] if line.uom_id else item.issue_uom
        base = masterdata.convert(line.qty, uom, item.base_uom, item)
        if not 0 < base <= MAX_QTY:
            raise invalid(f"{field}.qty", "The quantity is out of range.", "পরিমাণ সীমার বাইরে।", "out_of_range")
        rows.append(
            RequisitionLine(
                organization=organization, requisition=requisition, line_no=number + 1, item=item, uom=uom,
                qty=line.qty, base_qty=base, purpose=line.purpose, created_by=actor, updated_by=actor,
            )
        )  # fmt: skip
    RequisitionLine.objects.bulk_create(rows)


def _store(organization: Organization, warehouse_id: uuid.UUID) -> Any:
    """Any active store of the organization may be asked: asking moves nothing (D-081)."""
    store = warehouses.warehouses(organization).filter(pk=warehouse_id).first()
    if store is None:
        raise NotFoundError()
    if not store.is_active:
        raise invalid("warehouse", "This warehouse is deactivated.", "গুদামটি নিষ্ক্রিয়।", "inactive")
    return store


@transaction.atomic
def create(
    actor: User,
    organization: Organization,
    warehouse_id: uuid.UUID,
    header: dict[str, Any],
    lines: Sequence[AskedLine],
) -> Requisition:
    if not rbac.effective_scope(actor, organization, CREATE).granted:
        raise PermissionDeniedError()
    employee = accounts.employees_of(organization).filter(user=actor, is_active=True).first()
    unit = _org_unit(actor, organization, header.get("org_unit"), employee.org_unit_id if employee else None)
    store = _store(organization, warehouse_id)
    number = settings_services.next_number(
        organization, DOC_TYPE, timezone.localdate(), default_prefix="REQ", warehouse_id=store.pk
    )
    requisition = Requisition.objects.create(
        organization=organization, number=number, warehouse=store, requester=actor, employee=employee,
        org_unit=unit, created_by=actor, updated_by=actor,
        **{n: header[n] for n in HEADER_FIELDS if n in header},
    )  # fmt: skip
    _write_lines(actor, organization, requisition, lines)
    _audit(actor, "created", requisition, {})
    return requisition


def _own(actor: User, organization: Organization, pk: uuid.UUID, if_match: str | None) -> Requisition:
    """The requester's own requisition, locked and at the version they read."""
    from .. import selectors

    if not selectors.requisitions(actor, organization).filter(pk=pk).exists():
        raise NotFoundError()
    requisition = Requisition.objects.select_for_update().get(pk=pk)
    if requisition.requester_id != actor.pk or not rbac.effective_scope(actor, organization, CREATE).granted:
        raise PermissionDeniedError()
    requisition.check_if_match(if_match)
    return requisition


@transaction.atomic
def update(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    if_match: str | None,
    header: dict[str, Any],
    lines: Sequence[AskedLine] | None,
) -> Requisition:
    """A draft only."""
    requisition = _own(actor, organization, pk, if_match)
    if requisition.state != RequisitionState.DRAFT:
        raise InvalidState()
    before = _summary(requisition)
    for name in HEADER_FIELDS:
        if name in header:
            setattr(requisition, name, header[name])
    if "warehouse" in header:
        requisition.warehouse = _store(organization, header["warehouse"])
    if "org_unit" in header:
        own = requisition.employee.org_unit_id if requisition.employee else None
        requisition.org_unit = _org_unit(actor, organization, header["org_unit"], own)
    requisition.updated_by = actor
    requisition.save()
    if lines is not None:
        requisition.lines.all().delete()
        _write_lines(actor, organization, requisition, lines)
    _audit(actor, "updated", requisition, before)
    return requisition


def _check_entitlements(organization: Organization, requisition: Requisition) -> None:
    """Store what the rules say on each line; a BLOCK rule gone over refuses the submit."""
    lines = list(requisition.lines.select_related("item__category").order_by("line_no"))
    refused: list[dict[str, object]] = []
    for number, (line, hits) in enumerate(
        zip(lines, entitlements.evaluate(organization, requisition, lines), strict=True)
    ):
        line.entitlement = [h.stored() for h in hits]
        refused += [
            {
                "field": f"lines[{number}]",
                "code": "entitlement_exceeded",
                "message": f"{line.item.code}: {h.allowed} per {h.period.lower()}, {h.used} used, {h.asked} asked.",
            }
            for h in hits
            if h.over and h.mode == EntitlementMode.BLOCK
        ]
    if refused:
        raise UnprocessableError(
            "This is more than your entitlement.",
            message_bn="এটি আপনার প্রাপ্যতার বেশি।",
            code="entitlement_exceeded",
            details=refused,
        )
    RequisitionLine.objects.bulk_update(lines, ["entitlement"])


@transaction.atomic
def submit(actor: User, organization: Organization, pk: uuid.UUID, if_match: str | None) -> Requisition:
    requisition = _own(actor, organization, pk, if_match)
    if requisition.state != RequisitionState.DRAFT:
        raise InvalidState()
    _store(organization, requisition.warehouse_id)
    if requisition.lines.filter(item__is_active=False).exists():
        raise invalid("lines", "An item is deactivated.", "একটি পণ্য নিষ্ক্রিয়।", "inactive")
    before = _summary(requisition)
    _check_entitlements(organization, requisition)
    for line in requisition.lines.all():  # what was asked, until an approver lowers it
        line.approved_base_qty = line.base_qty
        line.save(update_fields=["approved_base_qty", "updated_at"])
    requisition.state = RequisitionState.PENDING_APPROVAL
    requisition.submitted_at, requisition.decided_at, requisition.decision_comment = timezone.now(), None, ""
    requisition.updated_by = actor
    requisition.save()
    _audit(actor, "submitted", requisition, before)
    _announce("submitted", requisition)
    engine.start(actor, organization, APPROVAL_TYPE, requisition.pk)
    return Requisition.objects.get(pk=pk)


@transaction.atomic
def cancel(actor: User, organization: Organization, pk: uuid.UUID, if_match: str | None) -> Requisition:
    requisition = _own(actor, organization, pk, if_match)
    if requisition.state not in (RequisitionState.DRAFT, RequisitionState.PENDING_APPROVAL, *fulfilment.OPEN):
        raise InvalidState()
    before = _summary(requisition)
    engine.withdraw(actor, organization, APPROVAL_TYPE, requisition.pk)
    requisition.state, requisition.updated_by = RequisitionState.CANCELLED, actor
    requisition.save()
    fulfilment.release_all(actor, organization, requisition)
    _audit(actor, "cancelled", requisition, before)
    return requisition


@transaction.atomic
def set_approved(
    actor: User, organization: Organization, pk: uuid.UUID, quantities: dict[uuid.UUID, Decimal]
) -> Requisition:
    """An approver it waits for may lower what will be approved (base units), before answering."""
    from .. import selectors

    if not selectors.requisitions(actor, organization).filter(pk=pk).exists():
        raise NotFoundError()
    requisition = Requisition.objects.select_for_update().get(pk=pk)
    if requisition.state != RequisitionState.PENDING_APPROVAL:
        raise InvalidState()
    # the approver list is a snapshot: the right is checked as it is now
    if not selectors.waits_for(actor, organization, pk) or not engine.may_approve(actor, organization, requisition):
        raise PermissionDeniedError()
    lines = {x.pk: x for x in requisition.lines.all()}
    changes = {}
    for line_id, qty in quantities.items():
        line = lines.get(line_id)
        if line is None:
            raise NotFoundError()
        if not 0 <= qty <= line.base_qty:
            raise invalid(
                "lines", "Between nothing and what was asked.", "শূন্য থেকে চাহিদার মধ্যে দিন।", "out_of_range"
            )
        if qty != line.approved_base_qty:
            changes[str(line.line_no)] = [str(line.approved_base_qty), str(qty)]
            line.approved_base_qty = qty
            line.save(update_fields=["approved_base_qty", "updated_at"])
    if not any(x.approved_base_qty > 0 for x in lines.values()):
        raise invalid(
            "lines", "To approve nothing, reject the requisition.", "কিছুই অনুমোদন না করলে প্রত্যাখ্যান করুন।"
        )
    if changes:
        audit.record(actor, "workflow.requisition.quantities_changed", requisition, {"after": changes})
    return requisition


# ---------------------------------------------------------------- what the approval engine calls
def _decided(actor: User | None, organization: Organization, pk: uuid.UUID, state: str, comment: str) -> Requisition:
    requisition = Requisition.objects.for_org(organization).select_for_update().get(pk=pk)
    before = _summary(requisition)
    requisition.state, requisition.decision_comment = state, comment[:500]
    requisition.decided_at, requisition.updated_by = timezone.now(), actor
    requisition.save()
    _audit(actor, str(state).lower(), requisition, before)
    return requisition


def approved(actor: User | None, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    requisition = _decided(actor, organization, pk, RequisitionState.APPROVED, comment)
    fulfilment.on_approval(actor, organization, requisition)
    _announce("approved", requisition, comment)


def rejected(actor: User | None, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    _announce("rejected", _decided(actor, organization, pk, RequisitionState.REJECTED, comment), comment)


def returned(actor: User | None, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    _decided(actor, organization, pk, RequisitionState.DRAFT, comment)
