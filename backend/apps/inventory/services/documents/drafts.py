"""What every editable stock document does the same way (6.2): create, change, cancel and post a draft.

A draft reserves and moves nothing. It is checked only for what would make it meaningless (another organization's
rows, a location of another warehouse, a lot of another item); stock, location status, capacity and item policies are
decided when it is posted, by the posting service. Posting locks the document row, so it posts once."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from django.db import transaction

from apps.masterdata import services as masterdata
from apps.masterdata.models import UOM, Item
from apps.warehouses import selectors as warehouse_selectors
from apps.warehouses.models import Location
from apps.workflow.services import engine as approvals
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import InvalidState, NotFoundError, PermissionDeniedError, ValidationFailed
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from ... import selectors
from ...models import (
    DocumentState,
    InventoryStatus,
    LineDirection,
    StockDocument,
    StockDocumentLine,
    TransactionType,
)
from ..dimensions import Resolver
from ..posting import Identification, PostingLine, PostingRequest, PostingResult, post_transaction

MAX_LINES = 500
HEADER_FIELDS = ("supplier_id", "counterparty_id", "reason_code", "reference_no", "purpose", "remarks")


@dataclass(frozen=True)
class DocumentLine:
    item_id: uuid.UUID
    qty: Decimal
    uom_id: uuid.UUID | None = None  # None: the item's base unit
    location_id: uuid.UUID | None = None
    status_id: uuid.UUID | None = None  # None: AVAILABLE
    lot_id: uuid.UUID | None = None
    lot_no: str = ""  # stock in: instead of `lot_id`, the item's lot with this number, made if it has none
    mfg_date: date | None = None
    expiry_date: date | None = None
    unit_id: uuid.UUID | None = None
    serial_no: str = ""  # stock in: of the unit this line creates
    unit_cost: Decimal | None = None  # incoming: per entered unit
    remarks: str = ""
    direction: str = ""  # adjustment: IN or OUT
    to_status_id: uuid.UUID | None = None  # status change
    pool_id: uuid.UUID | None = None  # None: the unit's own, else the default (CR-101)
    grade_id: uuid.UUID | None = None
    to_pool_id: uuid.UUID | None = None  # pool move
    to_grade_id: uuid.UUID | None = None
    identification_method: str = "MANUAL"
    scanned_values: tuple[str, ...] = ()


class Statuses:
    """An organization's statuses, by id and by code."""

    def __init__(self, organization: Organization) -> None:
        self.by_id = {x.pk: x for x in selectors.statuses(organization)}
        self.by_code = {x.code: x for x in self.by_id.values()}

    def get(self, pk: uuid.UUID | None, default: str = "") -> InventoryStatus:
        """The status `pk`, else the one with code `default`; 404 when there is none."""
        found = self.by_id.get(pk) if pk else self.by_code.get(default)
        if found is None:
            raise NotFoundError()
        return found


@dataclass(frozen=True)
class Kind:
    """What one kind of document (`stock_in.py`, `stock_out.py`, `returns.py`, ...) does its own way."""

    code: str
    permission: str
    txn_type: str
    source_doc_type: str
    event: str  # published after posting; "" for none
    receiver_required: bool
    reason_required: bool
    # (line, statuses by id, statuses by code) -> (direction, status, status after a change)
    line_rule: Callable[[DocumentLine, Statuses, int], tuple[str, InventoryStatus, InventoryStatus | None]]
    # (actor, organization, document, line index, stored line) -> what the posting service moves
    posting_line: Callable[[User, Organization, StockDocument, int, StockDocumentLine], PostingLine]
    # where an incoming line goes when it names no place: (organization, warehouse, item, status)
    default_location: Callable[[Organization, uuid.UUID, Item, InventoryStatus], Location | None] | None = None
    # one more check before posting: (actor, organization, document); raises to refuse, False when the post was
    # taken as an approval and more are needed
    check_post: Callable[[User, Organization, StockDocument], bool] | None = None
    approval_type: str = ""  # the kind the approval engine knows it by, when it can need approval


def invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def as_entered(direction: str) -> Callable[[DocumentLine, Statuses, int], tuple[str, InventoryStatus, None]]:
    """Lines all go one way, in the status given (AVAILABLE when none)."""

    def rule(line: DocumentLine, statuses: Statuses, number: int) -> tuple[str, InventoryStatus, None]:
        return direction, statuses.get(line.status_id, "AVAILABLE"), None

    return rule


def check_scope(kind: Kind, actor: User, organization: Organization, warehouse_id: uuid.UUID) -> None:
    """403 without the permission; a warehouse outside its scope, or of another organization, is 404."""
    scope = effective_scope(actor, organization, kind.permission)
    if not scope.granted:
        raise PermissionDeniedError()
    if not warehouse_selectors.warehouses_in_scope(organization, scope).filter(pk=warehouse_id).exists():
        raise NotFoundError()


def _require_reason(organization: Organization, kind: Kind, code: str) -> None:
    if not code:
        if kind.reason_required:
            raise invalid("reason_code", "A reason is required.", "কারণ আবশ্যক।", "required")
        return
    if not selectors.adjustment_reasons(organization).filter(code=code).exists():
        raise invalid("reason_code", "Unknown reason.", "অজানা কারণ।", "not_found")


def _references(organization: Organization, kind: Kind, header: dict[str, Any]) -> None:
    _require_reason(organization, kind, header.get("reason_code", ""))
    masterdata.supplier_for_document(organization, header.get("supplier_id"))
    masterdata.party_for_document(organization, header.get("counterparty_id"))
    if kind.receiver_required and header.get("counterparty_id") is None:
        _require_receiver()


def _require_receiver() -> None:
    raise invalid("counterparty", "Say who it goes to or comes from.", "কাকে বা কার কাছ থেকে তা লিখুন।", "required")


def _write_lines(
    actor: User, organization: Organization, kind: Kind, document: StockDocument, lines: Sequence[DocumentLine]
) -> None:
    if not 1 <= len(lines) <= MAX_LINES:
        raise invalid("lines", f"A document has 1 to {MAX_LINES} lines.", "লাইন সংখ্যা সঠিক নয়।", "out_of_range")
    items = {x.pk: x for x in Item.objects.filter(organization=organization, pk__in={x.item_id for x in lines})}
    uoms = set(
        UOM.objects.filter(organization=organization, pk__in={x.uom_id for x in lines if x.uom_id}).values_list(
            "pk", flat=True
        )
    )
    locations = {
        x.pk: x
        for x in warehouse_selectors.locations(organization).filter(
            pk__in={x.location_id for x in lines if x.location_id}
        )
    }
    statuses = Statuses(organization)
    lots = dict(
        selectors.lots(organization).filter(pk__in={x.lot_id for x in lines if x.lot_id}).values_list("pk", "item_id")
    )
    unit_ids = {x.unit_id for x in lines if x.unit_id}
    units = dict(selectors.units(organization).filter(pk__in=unit_ids).values_list("pk", "item_id"))
    dimensions = Resolver(organization, unit_ids)
    rows = []
    for number, line in enumerate(lines):
        field = f"lines[{number}]"
        item = items.get(line.item_id)
        if item is None or (line.uom_id and line.uom_id not in uoms):
            raise NotFoundError()
        direction, status, to_status = kind.line_rule(line, statuses, number)
        for pk, found, what in ((line.lot_id, lots, "lot"), (line.unit_id, units, "unit")):
            if pk is None:
                continue
            if pk not in found:
                raise NotFoundError()
            if found[pk] != item.pk:
                raise invalid(f"{field}.{what}", "It belongs to another item.", "এটি অন্য পণ্যের।", "wrong_item")
        location = None
        if line.location_id:
            location = locations.get(line.location_id)
            if location is None:
                raise NotFoundError()
            if location.warehouse_id != document.warehouse_id:
                raise invalid(
                    f"{field}.location",
                    "The location is not in this warehouse.",
                    "অবস্থানটি এই গুদামের নয়।",
                    "wrong_warehouse",
                )
        elif kind.default_location is not None and direction == LineDirection.IN:
            location = kind.default_location(organization, document.warehouse_id, item, status)
        if "IN_TRANSIT" in (status.code, to_status and to_status.code, location and location.system_type):
            # stock on the road belongs to its transfer: only receiving or settling it there moves it
            raise invalid(
                field, "Stock in transit is moved by its transfer.", "পথের মজুত স্থানান্তর থেকেই সরে।", "in_transit"
            )
        unit_leaving = line.unit_id if direction != LineDirection.IN else None
        pool_id, grade_id = dimensions(line.pool_id, line.grade_id, unit_leaving)
        to_pool_id = to_grade_id = None
        if kind.txn_type == TransactionType.POOL_MOVE:
            to = dimensions(line.to_pool_id or pool_id, line.to_grade_id or grade_id)
            if to == (pool_id, grade_id):
                raise invalid(f"{field}.to_pool", "Nothing would change.", "কিছুই বদলাবে না।", "no_change")
            to_pool_id, to_grade_id = to
        rows.append(
            StockDocumentLine(
                pool_id=pool_id,
                grade_id=grade_id,
                to_pool_id=to_pool_id,
                to_grade_id=to_grade_id,
                organization=organization,
                document=document,
                line_no=number + 1,
                item=item,
                qty=line.qty,
                uom_id=line.uom_id or item.base_uom_id,
                location=location,
                status=status,
                to_status=to_status,
                direction=direction,
                lot_id=line.lot_id,
                lot_no=line.lot_no.strip(),
                mfg_date=line.mfg_date,
                expiry_date=line.expiry_date,
                unit_id=line.unit_id,
                serial_no=line.serial_no.strip(),
                unit_cost=line.unit_cost if direction == LineDirection.IN else None,
                remarks=line.remarks,
                identification_method=line.identification_method,
                scanned_values=list(line.scanned_values),
                created_by=actor,
                updated_by=actor,
            )
        )
    StockDocumentLine.objects.bulk_create(rows)


def _summary(document: StockDocument) -> dict[str, Any]:
    fields = {name: str(getattr(document, name) or "") for name in HEADER_FIELDS}
    fields["state"] = document.state
    fields["lines"] = str(document.lines.count())
    return fields


def _audit(actor: User, action: str, document: StockDocument, before: dict[str, Any]) -> None:
    prefix = f"inventory.{document.kind.lower()}"
    changes = audit.diff(before, _summary(document))
    audit.record(actor, f"{prefix}.{action}", document, changes, org_unit_id=document.warehouse.org_unit_id)


def _locked(kind: Kind, actor: User, organization: Organization, pk: uuid.UUID, if_match: str | None) -> StockDocument:
    """The draft, row-locked: 404 outside the organization or the scope, 412 stale version, 409 not a draft."""
    document = (
        StockDocument.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("warehouse")
        .filter(pk=pk, kind=kind.code)
        .first()
    )
    if document is None:
        raise NotFoundError()
    check_scope(kind, actor, organization, document.warehouse_id)
    document.check_if_match(if_match)
    if document.state != DocumentState.DRAFT:
        raise InvalidState()
    return document


@transaction.atomic
def create(
    kind: Kind,
    actor: User,
    organization: Organization,
    warehouse_id: uuid.UUID,
    header: dict[str, Any],
    lines: Sequence[DocumentLine],
) -> StockDocument:
    check_scope(kind, actor, organization, warehouse_id)
    _references(organization, kind, header)
    warehouse = warehouse_selectors.warehouses(organization).get(pk=warehouse_id)
    document = StockDocument.objects.create(
        organization=organization,
        kind=kind.code,
        warehouse=warehouse,
        created_by=actor,
        updated_by=actor,
        **{name: header[name] for name in HEADER_FIELDS if name in header},
    )
    _write_lines(actor, organization, kind, document, lines)
    _audit(actor, "created", document, {})
    return document


@transaction.atomic
def update(
    kind: Kind,
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    if_match: str | None,
    header: dict[str, Any],
    lines: Sequence[DocumentLine] | None,
) -> StockDocument:
    """Change the header fields given and, when `lines` is given, replace all lines."""
    document = _locked(kind, actor, organization, pk, if_match)
    before = _summary(document)
    wanted = {name: header.get(name, getattr(document, name)) for name in HEADER_FIELDS}
    # only what is being changed is checked again: a party deactivated since does not freeze the draft until posting
    if "reason_code" in header:
        _require_reason(organization, kind, header["reason_code"])
    if kind.receiver_required and wanted["counterparty_id"] is None:
        _require_receiver()
    masterdata.supplier_for_document(organization, header.get("supplier_id"))
    masterdata.party_for_document(organization, header.get("counterparty_id"))
    for name, value in wanted.items():
        setattr(document, name, value)
    document.updated_by = actor
    document.save()
    if lines is not None:
        document.lines.all().delete()
        _write_lines(actor, organization, kind, document, lines)
    if kind.approval_type:
        approvals.withdraw(actor, organization, kind.approval_type, document.pk)
    _audit(actor, "updated", document, before)
    return document


@transaction.atomic
def cancel(kind: Kind, actor: User, organization: Organization, pk: uuid.UUID, if_match: str | None) -> StockDocument:
    """A draft is not deleted: it stays, cancelled."""
    document = _locked(kind, actor, organization, pk, if_match)
    before = _summary(document)
    document.state, document.updated_by = DocumentState.CANCELLED, actor
    document.save()
    if kind.approval_type:
        approvals.withdraw(actor, organization, kind.approval_type, document.pk)
    _audit(actor, "cancelled", document, before)
    return document


def cancel_rejected(kind: Kind, actor: User, document: StockDocument) -> None:
    """The approval engine's refusal: the draft is cancelled."""
    before = _summary(document)
    document.state, document.updated_by = DocumentState.CANCELLED, actor
    document.save()
    _audit(actor, "cancelled", document, before)


def _placed(number: int, line: StockDocumentLine) -> StockDocumentLine:
    if line.location_id is None:
        raise invalid(f"lines[{number}].location", "Choose the location.", "অবস্থান বেছে নিন।", "required")
    return line


@transaction.atomic
def post(
    kind: Kind,
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    if_match: str | None,
    idempotency_key: str,
) -> tuple[StockDocument, PostingResult | None]:
    """Post the draft through the posting service. Any refusal leaves the draft as it was and writes nothing. No
    result: the document needs more approvals; the caller's was recorded and it is still a draft."""
    document = _locked(kind, actor, organization, pk, if_match)
    header = {name: getattr(document, name) for name in ("supplier_id", "counterparty_id", "reason_code")}
    _references(organization, kind, header)
    if kind.check_post is not None and not kind.check_post(actor, organization, document):
        return document, None
    before = _summary(document)
    stored = document.lines.order_by("line_no")
    request = PostingRequest(
        organization=organization,
        txn_type=kind.txn_type,
        warehouse_id=document.warehouse_id,
        lines=tuple(
            replace(
                kind.posting_line(actor, organization, document, number, _placed(number, line)),
                identification=Identification(line.identification_method, tuple(line.scanned_values)),
            )
            for number, line in enumerate(stored)
        ),
        counterparty_id=document.counterparty_id,
        reason_code=document.reason_code,
        remarks=document.remarks,
        source_doc_type=kind.source_doc_type,
        source_doc_id=document.pk,
    )
    result = post_transaction(request, actor, idempotency_key)
    document.state, document.transaction = DocumentState.POSTED, result.transaction
    document.number, document.updated_by = result.transaction.number, actor
    document.save()
    _audit(actor, "posted", document, before)
    if kind.event:
        events.publish(kind.event, organization_id=organization.pk, transaction_id=result.transaction.pk)
    return document, result
