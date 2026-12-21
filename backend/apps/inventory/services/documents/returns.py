"""Returns (6.3, CONCEPT §49): issued stock comes back into RETURNED or QUARANTINED, where nobody can issue it, until
it is inspected. Inspection posts a STATUS_CHANGE to AVAILABLE, DAMAGED or SCRAP_PENDING, in the same place, in as
many parts as needed. FUTURE(12.4): scrap-pending stock is condemned and disposed of.

Named `returns` because `return` is a Python keyword."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import partial

from django.db import transaction

from apps.masterdata import services as masterdata
from apps.masterdata.models import UOM, Item
from apps.warehouses import selectors as warehouse_selectors
from apps.warehouses.models import Location
from core.accounts.models import User
from core.common.exceptions import InvalidState, NotFoundError, UnprocessableError
from core.organizations.models import Organization

from ... import selectors
from ...models import (
    DocumentKind,
    DocumentState,
    InventoryStatus,
    LineDirection,
    StockDocument,
    TransactionState,
    TransactionType,
)
from .. import defaults
from ..posting import PostingLine, PostingRequest, PostingResult, post_transaction
from . import drafts, stock_in

HELD = ("RETURNED", "QUARANTINED")
DECISIONS = ("AVAILABLE", "DAMAGED", "SCRAP_PENDING")
INSPECTION_SOURCE = "inventory.return_inspection"


@dataclass(frozen=True)
class Inspection:
    line_id: uuid.UUID
    decision: str  # one of DECISIONS
    qty: Decimal | None = None  # in the line's unit; None: all that is left of the line


def _line_rule(line: drafts.DocumentLine, statuses: drafts.Statuses, number: int) -> tuple[str, InventoryStatus, None]:
    status = statuses.get(line.status_id, "RETURNED")
    if status.code not in HELD:
        raise drafts.invalid(
            f"lines[{number}].status",
            "Returned stock waits as returned or quarantined.",
            "ফেরত মজুত ফেরত বা কোয়ারেন্টাইন অবস্থায় অপেক্ষা করে।",
        )
    return LineDirection.IN, status, None


def _default_location(
    organization: Organization, warehouse_id: uuid.UUID, item: Item, status: InventoryStatus
) -> Location | None:
    if status.code == "QUARANTINED":
        places = warehouse_selectors.locations(organization).filter(warehouse_id=warehouse_id)
        return places.filter(system_type="QUARANTINE").first()
    return stock_in.default_location(organization, warehouse_id, item, status)


KIND = drafts.Kind(
    code=DocumentKind.RETURN,
    permission="inventory.return.post",
    txn_type=TransactionType.RETURN,
    source_doc_type="inventory.return",
    event="",
    receiver_required=True,  # who brings it back
    reason_required=False,
    line_rule=_line_rule,
    posting_line=stock_in.posting_line_in,
    default_location=_default_location,
)

create = partial(drafts.create, KIND)
update = partial(drafts.update, KIND)
cancel = partial(drafts.cancel, KIND)
post = partial(drafts.post, KIND)


@transaction.atomic
def inspect(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    inspections: Sequence[Inspection],
    idempotency_key: str,
    remarks: str = "",
) -> PostingResult:
    """Decide on returned stock. 409 `invalid_state` unless the return is posted and not reversed; 422
    `over_inspected` for more than still waits. The document row is locked, so inspections run one at a time."""
    document = (
        StockDocument.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("warehouse", "transaction")
        .filter(pk=pk, kind=KIND.code)
        .first()
    )
    if document is None:
        raise NotFoundError()
    drafts.check_scope(KIND, actor, organization, document.warehouse_id)
    if (
        document.state != DocumentState.POSTED
        or document.transaction is None
        or document.transaction.state != TransactionState.POSTED
    ):
        raise InvalidState()
    if not inspections:
        raise drafts.invalid("lines", "Add at least one line.", "অন্তত একটি লাইন যোগ করুন।", "required")
    defaults.ensure_default_statuses(organization)
    statuses = drafts.Statuses(organization)
    waiting = {x.line.pk: x for x in selectors.return_waiting(document)}
    left: dict[object, Decimal] = {}
    for row in waiting.values():
        left[row.key] = left.get(row.key, Decimal(0)) + row.left
    lines = []
    for number, inspection in enumerate(inspections):
        field = f"lines[{number}]"
        found = waiting.get(inspection.line_id)
        if found is None:
            raise NotFoundError()
        if inspection.decision not in DECISIONS:
            raise drafts.invalid(f"{field}.decision", "Unknown decision.", "অজানা সিদ্ধান্ত।", "invalid_choice")
        item, posted = found.line.item, found.posted
        if inspection.qty is None:
            qty, uom, base_qty = found.left, item.base_uom, found.left
        else:
            uom = UOM.objects.get(organization=organization, pk=found.line.uom_id)
            qty, base_qty = inspection.qty, masterdata.convert(inspection.qty, uom, item.base_uom, item)
        if base_qty <= 0 or base_qty > left[found.key]:
            message = f"Only {left[found.key]} of {item.code} still waits for inspection."
            raise UnprocessableError(
                message,
                message_bn="পরিদর্শনের অপেক্ষায় এত পরিমাণ নেই।",
                code="over_inspected",
                details=[{"field": f"{field}.qty", "code": "over_inspected", "message": message}],
            )
        left[found.key] -= base_qty
        lines.append(
            PostingLine(
                item_id=item.pk,
                qty=qty,
                uom_id=uom.pk,
                from_location_id=posted.to_location_id,
                to_location_id=posted.to_location_id,
                from_status_id=posted.to_status_id,
                to_status_id=statuses.get(None, inspection.decision).pk,
                lot_id=posted.lot_id,
                unit_id=posted.unit_id,
                pool_id=posted.pool_id,
                grade_id=posted.grade_id,
            )
        )
    request = PostingRequest(
        organization=organization,
        txn_type=TransactionType.STATUS_CHANGE,
        warehouse_id=document.warehouse_id,
        lines=tuple(lines),
        remarks=remarks,
        source_doc_type=INSPECTION_SOURCE,
        source_doc_id=document.pk,
    )
    return post_transaction(request, actor, idempotency_key)
