"""Stock in (6.2): a receipt from a supplier or a party, into the chosen, default or receiving location. How a draft
lives is in `drafts.py`. FUTURE(10.3): a goods receipt note posts this kind of receipt."""

from __future__ import annotations

import uuid
from functools import partial

from apps.masterdata.models import Item
from apps.warehouses import selectors as warehouse_selectors
from apps.warehouses.models import Location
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
from .lots import lot_id


def default_location(
    organization: Organization, warehouse_id: uuid.UUID, item: Item, status: InventoryStatus
) -> Location | None:
    """Where stock in goes when the line does not say: the item's default location in this warehouse, if it can
    receive now, else the warehouse's receiving location."""
    policy = warehouse_selectors.item_policies(organization).filter(item=item, warehouse_id=warehouse_id).first()
    chosen = policy.default_location if policy is not None else None
    if chosen is not None and warehouse_selectors.can_post_to(chosen, warehouse_selectors.Direction.IN):
        return chosen
    places = warehouse_selectors.locations(organization).filter(warehouse_id=warehouse_id)
    return places.filter(system_type="RECEIVING").first()


def _line_rule(line: drafts.DocumentLine, statuses: drafts.Statuses, number: int) -> tuple[str, InventoryStatus, None]:
    available = statuses.get(None, "AVAILABLE")
    if statuses.get(line.status_id, "AVAILABLE").pk != available.pk:
        raise drafts.invalid(
            f"lines[{number}].status", "Stock comes in as available.", "মজুত ব্যবহারযোগ্য অবস্থায় আসে।"
        )
    return LineDirection.IN, available, None


def posting_line_in(
    actor: User, organization: Organization, document: StockDocument, number: int, line: StockDocumentLine
) -> PostingLine:
    lot = lot_id(
        actor,
        organization,
        number,
        line.item_id,
        lot=line.lot_id,
        lot_no=line.lot_no,
        mfg_date=line.mfg_date,
        expiry_date=line.expiry_date,
        supplier_id=document.supplier_id,
    )
    return PostingLine(
        item_id=line.item_id, qty=line.qty, uom_id=line.uom_id, to_location_id=line.location_id,
        to_status_id=line.status_id, lot_id=lot, unit_id=line.unit_id, unit_cost=line.unit_cost,
        serial_no=line.serial_no, remarks=line.remarks,
        pool_id=line.pool_id, grade_id=line.grade_id,
    )  # fmt: skip


KIND = drafts.Kind(
    code=DocumentKind.STOCK_IN,
    permission="inventory.stock_in.post",
    txn_type=TransactionType.RECEIPT,
    source_doc_type="inventory.stock_in",
    event="inventory.received",
    receiver_required=False,  # a receipt may have no supplier (CONCEPT §24)
    reason_required=False,
    line_rule=_line_rule,
    posting_line=posting_line_in,
    default_location=default_location,
)

create = partial(drafts.create, KIND)
update = partial(drafts.update, KIND)
cancel = partial(drafts.cancel, KIND)
post = partial(drafts.post, KIND)
