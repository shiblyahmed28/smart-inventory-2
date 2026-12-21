"""A write-off of lost custody as the approval engine sees it (9.6)."""

from __future__ import annotations

import uuid

from apps.inventory import selectors as inventory
from core.organizations.models import Organization

from . import registry
from .models import CustodyWriteOff, WriteOffState
from .services import custody


def load(organization: Organization, pk: uuid.UUID) -> registry.DocumentInfo | None:
    wanted = (
        CustodyWriteOff.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("record__item")
        .filter(pk=pk)
        .first()
    )
    if wanted is None:
        return None
    record = wanted.record
    costs = [
        x.avg_cost
        for x in inventory.item_valuations(organization).filter(item_id=record.item_id)
        if x.warehouse_id in (None, record.warehouse_id) and x.avg_cost is not None
    ]
    return registry.DocumentInfo(
        number=wanted.number,
        title=f"{wanted.number} · {record.item.code}",
        version=wanted.version,
        open_for_approval=wanted.state == WriteOffState.PENDING,
        warehouse_id=record.warehouse_id,
        requester_id=wanted.created_by_id,
        authors=frozenset(x for x in (wanted.created_by_id,) if x),
        value=wanted.qty * costs[0] if costs else None,
        category_ids=frozenset({record.item.category_id}),
    )


def _link(pk: uuid.UUID) -> str:
    """The register, showing the record the write-off is about."""
    number = CustodyWriteOff.objects.filter(pk=pk).values_list("number", flat=True).first()
    return f"/custody?search={number}" if number else "/custody"


def register() -> None:
    registry.register(
        registry.DocumentType(
            code=custody.APPROVAL_TYPE,
            name_en="Custody write-off",
            name_bn="হেফাজত অবলোপন",
            approve_permission="inventory.adjustment.post",
            submit_permission=custody.MANAGE,
            load=load,
            on_approved=custody.approved,
            on_rejected=custody.rejected,
            on_returned=custody.rejected,
            link=_link,
            default_step=True,
        )
    )
