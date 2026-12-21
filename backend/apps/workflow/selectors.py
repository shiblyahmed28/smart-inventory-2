"""Reads of the approval engine."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from apps.inventory import selectors as inventory
from apps.warehouses import selectors as warehouses
from apps.warehouses.models import Warehouse
from core.accounts import selectors as accounts
from core.accounts.models import User
from core.files.owners import OwnerRecord
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from . import registry
from .models import (
    ApprovalInstance,
    ApprovalWorkflow,
    CollectionSlot,
    CustodyRecord,
    CustodyState,
    EntitlementRule,
    InstanceStatus,
    Requisition,
    RequisitionState,
)


def workflows(organization: Organization) -> QuerySet[ApprovalWorkflow]:
    return ApprovalWorkflow.objects.for_org(organization).prefetch_related("steps__roles", "steps__users")


def warehouse(organization: Organization, pk: uuid.UUID) -> Warehouse | None:
    return warehouses.warehouses(organization).filter(pk=pk).first()


def reach(user: User, organization: Organization) -> Q:
    """The approvals whose document lies where the person may approve that kind of document. Q() of nothing when
    they may approve none."""
    found = Q(pk__in=())
    for kind in registry.all_types():
        scope = effective_scope(user, organization, kind.approve_permission)
        if not scope.granted:
            continue
        rows = Q(document_type=kind.code)
        if not scope.everything:
            where = Q(warehouse_id__in=scope.warehouse_ids)
            if kind.by_org_unit:
                where |= Q(org_unit_id__in=scope.org_unit_ids)
            rows &= where
        found |= rows
    return found


def inbox(user: User, organization: Organization) -> QuerySet[ApprovalInstance]:
    """What waits for this person, oldest first."""
    return (
        ApprovalInstance.objects.for_org(organization)
        .filter(reach(user, organization), status=InstanceStatus.PENDING, waiting_on__contains=[user.pk])
        .select_related("requester", "warehouse")
        .order_by("id")
    )


def visible(user: User, organization: Organization) -> QuerySet[ApprovalInstance]:
    """One's own requests, and those of the warehouses where one may approve that kind."""
    return (
        ApprovalInstance.objects.for_org(organization)
        .filter(reach(user, organization) | Q(requester=user))
        .select_related("requester", "warehouse", "workflow")
        .prefetch_related("actions__actor", "actions__delegated_to")
    )


def approved(organization: Organization, document_type: str, document_id: uuid.UUID, version: int) -> bool:
    return ApprovalInstance.objects.for_org(organization).filter(
        document_type=document_type, document_id=document_id, document_version=version,
        status=InstanceStatus.APPROVED,
    ).exists()  # fmt: skip


def pending(organization: Organization, document_type: str, document_id: uuid.UUID) -> ApprovalInstance | None:
    return (
        ApprovalInstance.objects.for_org(organization)
        .filter(document_type=document_type, document_id=document_id, status=InstanceStatus.PENDING)
        .first()
    )


def active_members(organization: Organization, ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    return set(
        User.objects.filter(
            pk__in=ids, is_active=True, memberships__organization=organization, memberships__is_active=True
        ).values_list("pk", flat=True)
    )


# ---------------------------------------------------------------- requisitions (9.3)
def requisitions(user: User, organization: Organization) -> QuerySet[Requisition]:
    """One's own; what one has to approve or has answered; the store's (for who issues there); and everything in
    reach for who holds `view_all`. Drafts are only their writer's."""
    mine = ApprovalInstance.objects.for_org(organization).filter(
        Q(waiting_on__contains=[user.pk]) | Q(actions__actor=user), document_type="requisition"
    )
    found = Q(requester=user) | (Q(pk__in=mine.values("document_id")) & ~Q(state=RequisitionState.DRAFT))
    issue = effective_scope(user, organization, "workflow.requisition.issue")
    if issue.granted:
        store = Q() if issue.everything else Q(warehouse_id__in=issue.warehouse_ids)
        found |= store & ~Q(state=RequisitionState.DRAFT)
    every = effective_scope(user, organization, "workflow.requisition.view_all")
    if every.granted:
        reached = (
            Q() if every.everything else Q(warehouse_id__in=every.warehouse_ids) | Q(org_unit_id__in=every.org_unit_ids)
        )
        found |= reached & ~Q(state=RequisitionState.DRAFT)
    return (
        Requisition.objects.for_org(organization)
        .filter(found)
        .select_related("warehouse", "requester", "employee", "org_unit")
    )


def sees_places(user: User, requisition: Requisition) -> bool:
    return any(
        effective_scope(user, requisition.organization, code).includes_warehouse(requisition.warehouse_id)
        for code in ("workflow.requisition.issue", "inventory.stock.view")
    )


def waits_for(user: User, organization: Organization, pk: uuid.UUID) -> bool:
    """The requisition's approval is waiting for this person."""
    return (
        ApprovalInstance.objects.for_org(organization)
        .filter(document_type="requisition", document_id=pk, waiting_on__contains=[user.pk])
        .exists()
    )


def stores(organization: Organization) -> list[Any]:
    """Every active store may be asked (D-081)."""
    return list(warehouses.warehouses(organization).filter(is_active=True).order_by("code"))


def requisition_owner(organization: Organization, pk: uuid.UUID) -> OwnerRecord | None:
    """For attachments: the requester's own, and whoever's scope covers the store."""
    found = Requisition.objects.for_org(organization).filter(pk=pk).first()
    if found is None:
        return None
    return OwnerRecord(found, found.org_unit_id, found.warehouse_id, frozenset({found.requester_id}))


def available(
    organization: Organization, warehouse_id: uuid.UUID, item_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    """What the store could issue now, in base units. Information only: nothing is held."""
    rows = inventory.stock_available(organization, [warehouse_id], {}).filter(item_id__in=item_ids)
    return {row["item_id"]: row["total_on_hand"] - row["total_reserved"] for row in rows}


def entitlement_rules(organization: Organization) -> QuerySet[EntitlementRule]:
    return EntitlementRule.objects.for_org(organization).select_related(
        "role", "org_unit", "employee", "item", "category", "extra_role"
    )


def holds(requisition: Requisition) -> list[Any]:
    """What is set aside for it now."""
    rows = inventory.reservations(requisition.organization, None, {"state": "ACTIVE"})
    return list(
        rows.filter(source_doc_type="workflow.requisition", source_doc_id=requisition.pk)
        .select_related("location", "lot", "unit")
        .order_by("item_id", "id")
    )


def collection_slots(user: User, organization: Organization) -> QuerySet[CollectionSlot]:
    """Times still to come, at every store (a requester may ask any), with how many chose each."""
    taken = Count(
        "requisitions",
        filter=Q(requisitions__state__in=(RequisitionState.APPROVED, RequisitionState.PARTIALLY_ISSUED)),
    )
    return (
        CollectionSlot.objects.for_org(organization)
        .filter(is_active=True, ends_at__gt=timezone.now())
        .select_related("warehouse")
        .annotate(taken=taken)
        .order_by("starts_at", "id")
    )


def waiting_count(organization: Organization, warehouse_ids: Collection[uuid.UUID]) -> int:
    """Requisitions of these stores that wait for approval."""
    return (
        Requisition.objects.for_org(organization)
        .filter(state=RequisitionState.PENDING_APPROVAL, warehouse_id__in=warehouse_ids)
        .count()
    )


def custody(user: User, organization: Organization) -> QuerySet[CustodyRecord]:
    """The register, for the warehouses the reader manages custody of."""
    scope = effective_scope(user, organization, "workflow.custody.manage")
    rows = _custody_rows(organization)
    if not scope.granted:
        return rows.none()
    return rows if scope.everything else rows.filter(warehouse_id__in=scope.warehouse_ids)


def _custody_rows(organization: Organization) -> QuerySet[CustodyRecord]:
    return CustodyRecord.objects.for_org(organization).select_related(
        "warehouse", "item__base_uom", "lot", "unit", "issued_txn", "party__user", "party__employee",
        "party__org_unit",
    ).prefetch_related("write_offs")  # fmt: skip


def _held_by(user_id: uuid.UUID | None, employee_id: uuid.UUID | None) -> Q:
    """Records of a person, however the issue named them: as a user or as an employee."""
    found = Q(pk__in=[])
    if user_id:
        found |= Q(party__user_id=user_id) | Q(party__employee__user_id=user_id)
    if employee_id:
        found |= Q(party__employee_id=employee_id)
    return found


def my_custody(user: User, organization: Organization) -> QuerySet[CustodyRecord]:
    own = accounts.employees_of(organization).filter(user=user).first()
    return _custody_rows(organization).filter(_held_by(user.pk, own.pk if own else None), state=CustodyState.OPEN)


def clearance(organization: Organization, employee: Any) -> QuerySet[CustodyRecord]:
    """Everything an employee still holds, anywhere."""
    # FUTURE(13.2): the HR exit integration asks this.
    return _custody_rows(organization).filter(_held_by(employee.user_id, employee.pk), state=CustodyState.OPEN)
