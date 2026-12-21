"""Stock out (6.2): an issue to any receiver party, from the picked location. How a draft lives is in `drafts.py`.
An issue against a requisition is posted by `apps/workflow/services/fulfilment.py`."""

from __future__ import annotations

from functools import partial

from core.accounts.models import User
from core.organizations.models import Organization

from ...models import DocumentKind, LineDirection, StockDocument, StockDocumentLine, TransactionType
from ..posting import PostingLine
from . import drafts


def posting_line_out(
    actor: User, organization: Organization, document: StockDocument, number: int, line: StockDocumentLine
) -> PostingLine:
    return PostingLine(
        item_id=line.item_id, qty=line.qty, uom_id=line.uom_id, from_location_id=line.location_id,
        from_status_id=line.status_id, lot_id=line.lot_id, unit_id=line.unit_id, remarks=line.remarks,
        pool_id=line.pool_id, grade_id=line.grade_id,
    )  # fmt: skip


KIND = drafts.Kind(
    code=DocumentKind.STOCK_OUT,
    permission="inventory.stock_out.post",
    txn_type=TransactionType.ISSUE,
    source_doc_type="inventory.stock_out",
    event="inventory.issued",
    receiver_required=True,
    reason_required=False,
    line_rule=drafts.as_entered(LineDirection.OUT),
    posting_line=posting_line_out,
)

create = partial(drafts.create, KIND)
update = partial(drafts.update, KIND)
cancel = partial(drafts.cancel, KIND)
post = partial(drafts.post, KIND)
