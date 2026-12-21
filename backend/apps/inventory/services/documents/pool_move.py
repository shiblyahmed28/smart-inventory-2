"""Pool moves (CR-101): stock stays where it is and in its status, and changes pool, grade or both."""

from __future__ import annotations

from functools import partial

from core.accounts.models import User
from core.organizations.models import Organization

from ...models import DocumentKind, InventoryStatus, LineDirection, StockDocument, StockDocumentLine, TransactionType
from ..posting import PostingLine
from . import drafts


def _line_rule(line: drafts.DocumentLine, statuses: drafts.Statuses, number: int) -> tuple[str, InventoryStatus, None]:
    if line.to_pool_id is None and line.to_grade_id is None:
        raise drafts.invalid(
            f"lines[{number}].to_pool",
            "Say which pool or grade it goes to.",
            "কোন পুল বা গ্রেডে যাবে তা দিন।",
            "required",
        )
    return LineDirection.MOVE, statuses.get(line.status_id, "AVAILABLE"), None


def _posting_line(
    actor: User, organization: Organization, document: StockDocument, number: int, line: StockDocumentLine
) -> PostingLine:
    return PostingLine(
        item_id=line.item_id, qty=line.qty, uom_id=line.uom_id, from_location_id=line.location_id,
        to_location_id=line.location_id, from_status_id=line.status_id, to_status_id=line.status_id,
        lot_id=line.lot_id, unit_id=line.unit_id, remarks=line.remarks, pool_id=line.pool_id,
        grade_id=line.grade_id, to_pool_id=line.to_pool_id, to_grade_id=line.to_grade_id,
    )  # fmt: skip


KIND = drafts.Kind(
    code=DocumentKind.POOL_MOVE,
    permission="inventory.pool.move",
    txn_type=TransactionType.POOL_MOVE,
    source_doc_type="inventory.pool_move",
    event="",
    receiver_required=False,
    reason_required=False,
    line_rule=_line_rule,
    posting_line=_posting_line,
)

create = partial(drafts.create, KIND)
update = partial(drafts.update, KIND)
cancel = partial(drafts.cancel, KIND)
post = partial(drafts.post, KIND)
