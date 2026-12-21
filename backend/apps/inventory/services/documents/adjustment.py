"""Adjustments (6.3, CONCEPT §50): stock found or missing, always with a reason, each line into or out of stock.

With `inventory.adjustment_approval` on, whoever posts is not whoever wrote the draft: the posting is the approval.
FUTURE(12.2): audit variances post AUDIT_ADJUSTMENT."""

from __future__ import annotations

import uuid
from functools import partial

from apps.workflow import selectors as approval_selectors
from apps.workflow.models import InstanceStatus
from apps.workflow.services import engine as approvals
from core.accounts.models import User
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_selectors

from ...models import (
    DocumentKind,
    InventoryStatus,
    LineDirection,
    StockDocument,
    StockDocumentLine,
    TransactionType,
)
from ..posting import PostingLine
from . import drafts, stock_in, stock_out

APPROVAL_SETTING = "inventory.adjustment_approval"
APPROVAL_TYPE = "adjustment"


def _line_rule(line: drafts.DocumentLine, statuses: drafts.Statuses, number: int) -> tuple[str, InventoryStatus, None]:
    if line.direction not in (LineDirection.IN, LineDirection.OUT):
        raise drafts.invalid(
            f"lines[{number}].direction", "Say whether it adds or removes.", "যোগ না বাদ তা বলুন।", "required"
        )
    return line.direction, statuses.get(line.status_id, "AVAILABLE"), None


def _posting_line(
    actor: User, organization: Organization, document: StockDocument, number: int, line: StockDocumentLine
) -> PostingLine:
    build = stock_in.posting_line_in if line.direction == LineDirection.IN else stock_out.posting_line_out
    return build(actor, organization, document, number, line)


def _approval_gate(actor: User, organization: Organization, document: StockDocument) -> bool:
    """With the setting on, a post by another person than the writer is that person's approval; it posts when the
    chain is complete (by default one step, so at once)."""
    if not settings_selectors.get(APPROVAL_SETTING, org=organization, warehouse=document.warehouse_id):
        return True
    if approval_selectors.approved(organization, APPROVAL_TYPE, document.pk, document.version):
        return True
    instance = approvals.approve_now(actor, organization, APPROVAL_TYPE, document.pk)
    return instance.status == InstanceStatus.APPROVED


def rejected(actor: User, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    """Called by the approval engine: a rejected adjustment is cancelled, never posted."""
    document = StockDocument.objects.for_org(organization).get(pk=pk)
    drafts.cancel_rejected(KIND, actor, document)


KIND = drafts.Kind(
    code=DocumentKind.ADJUSTMENT,
    permission="inventory.adjustment.post",
    txn_type=TransactionType.ADJUSTMENT,
    source_doc_type="inventory.adjustment",
    event="inventory.adjusted",
    receiver_required=False,
    reason_required=True,
    line_rule=_line_rule,
    posting_line=_posting_line,
    check_post=_approval_gate,
    approval_type=APPROVAL_TYPE,
)

create = partial(drafts.create, KIND)
update = partial(drafts.update, KIND)
cancel = partial(drafts.cancel, KIND)
post = partial(drafts.post, KIND)
