"""Status changes (6.3): stock stays where it is and goes from one status to another, with a reason."""

from __future__ import annotations

from functools import partial

from core.accounts.models import User
from core.organizations.models import Organization

from ...models import (
    DocumentKind,
    InventoryStatus,
    LineDirection,
    StockDocument,
    StockDocumentLine,
    TransactionType,
)
from ..posting import PostingLine
from . import drafts


def _line_rule(
    line: drafts.DocumentLine, statuses: drafts.Statuses, number: int
) -> tuple[str, InventoryStatus, InventoryStatus]:
    for name, pk in (("status", line.status_id), ("to_status", line.to_status_id)):
        if pk is None:
            raise drafts.invalid(f"lines[{number}].{name}", "Choose the status.", "অবস্থা বেছে নিন।", "required")
    before, after = statuses.get(line.status_id), statuses.get(line.to_status_id)
    if before.pk == after.pk:
        raise drafts.invalid(f"lines[{number}].to_status", "Nothing would change.", "কিছুই বদলাবে না।", "no_change")
    if not (before.counts_as_stock and after.counts_as_stock):  # an adjustment does that, with its permission
        raise drafts.invalid(
            f"lines[{number}].to_status",
            "Write stock off or back with an adjustment.",
            "মজুত বাদ দিতে বা ফেরাতে সমন্বয় করুন।",
            "write_off",
        )
    return LineDirection.MOVE, before, after


def _posting_line(
    actor: User, organization: Organization, document: StockDocument, number: int, line: StockDocumentLine
) -> PostingLine:
    return PostingLine(
        item_id=line.item_id, qty=line.qty, uom_id=line.uom_id, from_location_id=line.location_id,
        to_location_id=line.location_id, from_status_id=line.status_id, to_status_id=line.to_status_id,
        lot_id=line.lot_id, unit_id=line.unit_id, remarks=line.remarks,
        pool_id=line.pool_id, grade_id=line.grade_id,
    )  # fmt: skip


KIND = drafts.Kind(
    code=DocumentKind.STATUS_CHANGE,
    permission="inventory.status.change",
    txn_type=TransactionType.STATUS_CHANGE,
    source_doc_type="inventory.status_change",
    event="",
    receiver_required=False,
    reason_required=True,
    line_rule=_line_rule,
    posting_line=_posting_line,
)

create = partial(drafts.create, KIND)
update = partial(drafts.update, KIND)
cancel = partial(drafts.cancel, KIND)
post = partial(drafts.post, KIND)
