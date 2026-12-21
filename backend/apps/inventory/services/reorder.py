"""Warnings before stock runs out or expires (6.7). Nothing here writes stock: it reads balances after a posting or a
reservation and keeps `ReorderEvent`. FUTURE(10.1): purchase requisitions from the events; FUTURE(15.1): suggestions."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.warehouses.models import ItemWarehousePolicy
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import InvalidState, NotFoundError
from core.organizations import selectors as organizations
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_selectors

from ..models import InventoryBalance, InventoryMovement, ReorderEvent, ReorderState

EXPIRY_SETTING = "inventory.expiry_alert_days"
ACKNOWLEDGE = "inventory.reorder.acknowledge"
ZERO = Decimal(0)


def available(organization_id: uuid.UUID, item_id: uuid.UUID, warehouse_id: uuid.UUID) -> Decimal:
    """On hand less reserved, in statuses that may be issued, in the item's base unit."""
    total = InventoryBalance.objects.filter(
        organization_id=organization_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        status__available_for_issue=True,
    ).aggregate(total=Sum(F("on_hand") - F("reserved")))["total"]
    return total if total is not None else ZERO


@transaction.atomic
def evaluate(
    organization_id: uuid.UUID, item_id: uuid.UUID, warehouse_id: uuid.UUID, txn_id: uuid.UUID | None = None
) -> ReorderEvent | None:
    """Raise or resolve the event of one item in one warehouse. Returns the event raised now, if any."""
    # the lock on the policy row makes two evaluations of the same pair wait for each other
    policy = (
        ItemWarehousePolicy.objects.select_for_update()
        .filter(organization_id=organization_id, item_id=item_id, warehouse_id=warehouse_id)
        .first()
    )
    point = policy.reorder_point if policy else None
    current = (
        ReorderEvent.objects.select_for_update()
        .filter(organization_id=organization_id, item_id=item_id, warehouse_id=warehouse_id)
        .exclude(state=ReorderState.RESOLVED)
        .first()
    )
    if point is None and current is None:
        return None
    left = available(organization_id, item_id, warehouse_id)
    if point is None or left > point:
        if current is not None:
            current.state, current.resolved_at = ReorderState.RESOLVED, timezone.now()
            current.resolved_by_transaction_id = txn_id
            current.save(update_fields=["state", "resolved_at", "resolved_by_transaction", "updated_at"])
        return None
    if current is not None:
        return None
    assert policy is not None
    try:
        with transaction.atomic():
            made = ReorderEvent.objects.create(
                organization_id=organization_id,
                item_id=item_id,
                warehouse_id=warehouse_id,
                available_at_trigger=left,
                reorder_point=point,
                reorder_qty=policy.reorder_qty,
            )
    except IntegrityError:
        return None
    events.publish("inventory.low_stock", organization_id=organization_id, reorder_event_id=made.pk)
    return made


def _evaluate_all(
    organization_id: uuid.UUID, pairs: Iterable[tuple[uuid.UUID, uuid.UUID]], txn_id: uuid.UUID | None = None
) -> None:
    for item_id, warehouse_id in sorted(set(pairs)):  # one order, so two runs cannot deadlock
        evaluate(organization_id, item_id, warehouse_id, txn_id)


def connect() -> None:
    """Listen for what changes availability. Safe to call again (e.g. after a test cleared the bus)."""
    events.subscribe("inventory.posted", on_posted)
    events.subscribe("inventory.reserved_changed", on_reserved_changed)


def on_posted(*, organization_id: uuid.UUID, transaction_id: uuid.UUID, **_: object) -> None:
    pairs = InventoryMovement.objects.filter(organization_id=organization_id, txn_id=transaction_id).values_list(
        "item_id", "warehouse_id"
    )
    _evaluate_all(organization_id, pairs, transaction_id)


def on_reserved_changed(*, organization_id: uuid.UUID, pairs: list[tuple[uuid.UUID, uuid.UUID]], **_: object) -> None:
    _evaluate_all(organization_id, pairs)


@transaction.atomic
def acknowledge(actor: User | None, organization: Organization, pk: uuid.UUID) -> ReorderEvent:
    """409 unless it is open."""
    row = ReorderEvent.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if row is None:
        raise NotFoundError()
    if row.state != ReorderState.OPEN:
        raise InvalidState()
    row.state, row.acknowledged_at, row.acknowledged_by = ReorderState.ACKNOWLEDGED, timezone.now(), actor
    row.updated_by = actor
    row.save(update_fields=["state", "acknowledged_at", "acknowledged_by", "updated_by", "updated_at"])
    audit.record(actor, "inventory.reorder.acknowledged", row, {"after": {"state": row.state}})
    return row


def expiring_lots(organization: Organization, warehouse_id: uuid.UUID, today: date, days: int) -> list[uuid.UUID]:
    """Lots with stock in the warehouse whose expiry date is from today to `days` ahead, the soonest first."""
    rows = (
        InventoryBalance.objects.filter(
            organization_id=organization.pk,
            warehouse_id=warehouse_id,
            on_hand__gt=0,
            status__counts_as_stock=True,
            lot__expiry_date__gte=today,
            lot__expiry_date__lte=today + timedelta(days=days),
        )
        .values_list("lot_id", "lot__expiry_date")
        .distinct()
        .order_by("lot__expiry_date", "lot_id")
    )
    return [lot for lot, _ in rows]


def announce_expiring(today: date | None = None) -> int:
    """The daily digest: one event per warehouse that holds something about to expire. Returns how many."""
    today = today or timezone.localdate()
    sent = 0
    for organization in organizations.active_organizations():
        held = (
            InventoryBalance.objects.filter(organization_id=organization.pk, on_hand__gt=0, lot__isnull=False)
            .values_list("warehouse_id", flat=True)
            .distinct()
        )
        for warehouse_id in held:
            days = settings_selectors.get(EXPIRY_SETTING, org=organization, warehouse=warehouse_id)
            lots = expiring_lots(organization, warehouse_id, today, days)
            # one digest a day, also when the task is run or retried a second time (D-067)
            if lots and cache.add(f"inventory.expiring:{warehouse_id}:{today.isoformat()}", True, 172_800):
                events.publish(
                    "inventory.expiring",
                    organization_id=organization.pk,
                    warehouse_id=warehouse_id,
                    lot_ids=[str(x) for x in lots],
                    days=days,
                )
                sent += 1
    return sent
