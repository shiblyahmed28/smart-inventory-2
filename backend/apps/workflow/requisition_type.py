"""The requisition as the approval engine sees it."""

from __future__ import annotations

import uuid
from decimal import Decimal

from apps.inventory import selectors as inventory
from apps.warehouses import selectors as warehouses
from core.organizations.models import Organization

from . import registry
from .models import EntitlementMode, Requisition, RequisitionLine, RequisitionState
from .services import requisitions


def _value(organization: Organization, warehouse_id: uuid.UUID, lines: list[RequisitionLine]) -> Decimal | None:
    """What the items are worth now; None when the cost of any of them is not known."""
    costs: dict[uuid.UUID, Decimal] = {}
    for pool in inventory.item_valuations(organization).filter(item_id__in=[x.item_id for x in lines]):
        if pool.warehouse_id in (None, warehouse_id) and pool.avg_cost is not None:
            costs[pool.item_id] = pool.avg_cost
    if any(x.item_id not in costs for x in lines):
        return None
    return sum((x.base_qty * costs[x.item_id] for x in lines), Decimal(0))


def load(organization: Organization, pk: uuid.UUID) -> registry.DocumentInfo | None:
    requisition = Requisition.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if requisition is None:
        return None
    lines = list(requisition.lines.select_related("item").order_by("line_no"))
    extra = dict.fromkeys(
        uuid.UUID(hit["extra_role"])
        for line in lines
        for hit in line.entitlement
        if hit["over"] and hit["mode"] == EntitlementMode.EXTRA_APPROVAL and hit["extra_role"]
    )
    return registry.DocumentInfo(
        number=requisition.number,
        title=requisition.number,
        version=requisition.version,
        open_for_approval=requisition.state == RequisitionState.PENDING_APPROVAL,
        warehouse_id=requisition.warehouse_id,
        requester_id=requisition.requester_id,
        authors=frozenset(x for x in (requisition.created_by_id, requisition.requester_id) if x),
        value=_value(organization, requisition.warehouse_id, lines),
        category_ids=frozenset(x.item.category_id for x in lines),
        org_unit_id=requisition.org_unit_id,
        extra_steps=tuple(extra),
        qty_ratio=warehouses.qty_ratio(
            organization, requisition.warehouse_id, [(x.item_id, x.base_qty) for x in lines]
        ),
    )


def register() -> None:
    registry.register(
        registry.DocumentType(
            code=requisitions.APPROVAL_TYPE,
            name_en="Requisition",
            name_bn="রিকুইজিশন",
            approve_permission="workflow.requisition.approve",
            submit_permission=requisitions.CREATE,
            load=load,
            on_approved=requisitions.approved,
            on_rejected=requisitions.rejected,
            on_returned=requisitions.returned,
            link=lambda pk: f"/requisitions/{pk}",
            by_org_unit=True,
            announces_outcome=False,
            default_step=True,
        )
    )
