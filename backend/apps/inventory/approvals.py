"""The documents of this app that can need approval (9.1): adjustments and transfers. Registered with the engine in
`ready()`; the engine never imports this app."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from apps.masterdata import services as masterdata
from apps.warehouses import selectors as warehouses
from apps.workflow import registry
from core.audit import selectors as audit_selectors
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_selectors

from . import selectors
from .models import DocumentKind, DocumentState, LineDirection, StockDocument, StockTransfer, TransferState
from .services import transfers
from .services.documents import adjustment


def _authors(organization: Organization, document: Any, prefix: str) -> frozenset[uuid.UUID]:
    """Anyone who ever wrote it, not only the last one: a remark must not wash out the quantities someone typed."""
    wrote = audit_selectors.audit_logs(organization).filter(
        object_id=document.pk, action__in=(f"{prefix}.created", f"{prefix}.updated")
    )
    found = {document.created_by_id, document.updated_by_id, *wrote.values_list("actor_id", flat=True)}
    return frozenset(x for x in found if x is not None)


def _value(
    organization: Organization, warehouse_id: uuid.UUID, lines: Iterable[tuple[uuid.UUID, Decimal, Decimal | None]]
) -> Decimal | None:
    """(item, base quantity, unit cost if the line states one) at the average cost on record. None when a line has no
    cost at all: an unknown value must not slip under a "value of at least" condition."""
    lines = list(lines)
    costs: dict[uuid.UUID, Decimal] = {}
    pools = selectors.item_valuations(organization).filter(item_id__in=[x[0] for x in lines], avg_cost__isnull=False)
    for pool in pools:
        if pool.warehouse_id in (None, warehouse_id) and pool.avg_cost is not None:
            costs[pool.item_id] = pool.avg_cost
    total = Decimal(0)
    for item_id, qty, stated in lines:
        cost: Decimal | None = stated if stated is not None else costs.get(item_id)
        if cost is None:
            return None
        total += qty * cost
    return total


def _stated(line: Any) -> Decimal | None:
    """The cost of one base unit the line itself states (only a line into stock has one)."""
    if line.direction != LineDirection.IN or line.unit_cost is None:
        return None
    base = masterdata.convert(line.qty, line.uom, line.item.base_uom, line.item)
    return Decimal(line.unit_cost) * line.qty / base if base else None


def load_adjustment(organization: Organization, pk: uuid.UUID) -> registry.DocumentInfo | None:
    document = (
        StockDocument.objects.for_org(organization)
        .select_for_update()
        .filter(pk=pk, kind=DocumentKind.ADJUSTMENT)
        .first()
    )
    if document is None:
        return None
    lines = list(document.lines.select_related("item__base_uom", "uom"))
    asked = [(x.item_id, masterdata.convert(x.qty, x.uom, x.item.base_uom, x.item)) for x in lines]
    return registry.DocumentInfo(
        number=document.number,
        title=f"Adjustment {document.reference_no or document.created_at:%Y-%m-%d}".strip(),
        version=document.version,
        open_for_approval=document.state == DocumentState.DRAFT,
        warehouse_id=document.warehouse_id,
        requester_id=document.created_by_id,
        authors=_authors(organization, document, "inventory.adjustment"),
        value=_value(
            organization,
            document.warehouse_id,
            [(item, qty, _stated(x)) for (item, qty), x in zip(asked, lines, strict=True)],
        ),
        category_ids=frozenset(x.item.category_id for x in lines),
        qty_ratio=warehouses.qty_ratio(organization, document.warehouse_id, asked),
    )


def load_transfer(organization: Organization, pk: uuid.UUID) -> registry.DocumentInfo | None:
    transfer = StockTransfer.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if transfer is None:
        return None
    lines = list(transfer.lines.select_related("item"))
    return registry.DocumentInfo(
        number=transfer.number,
        title=transfer.number,
        version=transfer.version,
        open_for_approval=transfer.state == TransferState.DRAFT,
        warehouse_id=transfer.source_warehouse_id,
        requester_id=transfer.created_by_id,
        authors=_authors(organization, transfer, "inventory.transfer"),
        value=_value(organization, transfer.source_warehouse_id, [(x.item_id, x.base_qty, None) for x in lines]),
        category_ids=frozenset(x.item.category_id for x in lines),
        qty_ratio=warehouses.qty_ratio(
            organization, transfer.source_warehouse_id, [(x.item_id, x.base_qty) for x in lines]
        ),
    )


def _nothing(actor: Any, organization: Organization, pk: uuid.UUID, comment: str) -> None:
    """An approved adjustment is posted by the next post; a returned document simply stays the draft it is."""


def register() -> None:
    registry.register(
        registry.DocumentType(
            code=adjustment.APPROVAL_TYPE,
            name_en="Stock adjustment",
            name_bn="মজুত সমন্বয়",
            approve_permission=adjustment.KIND.permission,
            submit_permission=adjustment.KIND.permission,
            load=load_adjustment,
            on_approved=_nothing,
            on_rejected=adjustment.rejected,
            on_returned=_nothing,
            link=lambda pk: f"/adjustments/{pk}",
            required=lambda org, wh: bool(settings_selectors.get(adjustment.APPROVAL_SETTING, org=org, warehouse=wh)),
            default_step=True,
        )
    )
    registry.register(
        registry.DocumentType(
            code=transfers.APPROVAL_TYPE,
            name_en="Stock transfer",
            name_bn="মজুত স্থানান্তর",
            approve_permission=transfers.APPROVE,
            submit_permission=transfers.CREATE,
            load=load_transfer,
            on_approved=transfers.approved,
            on_rejected=transfers.rejected,
            on_returned=_nothing,
            link=lambda pk: f"/transfers/{pk}",
            required=lambda org, wh: bool(settings_selectors.get(transfers.APPROVAL_SETTING, org=org, warehouse=wh)),
            default_step=True,
        )
    )
