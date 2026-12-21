"""Holding stock back (6.5, B9): reserve, release, expire. Consuming happens inside a posting, which names the
reservation on its line. The balance itself is written only by `posting.change_reserved`, under the posting locks.
An approved requisition reserves here (`apps/workflow/services/fulfilment.py`)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.masterdata.models import Item, Tracking
from apps.warehouses import selectors as warehouse_selectors
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import InvalidState, NotFoundError, ValidationFailed
from core.organizations.models import Organization

from .. import selectors
from ..models import ReservationState, StockReservation
from .dimensions import Resolver
from .posting import change_reserved, key_of


@dataclass(frozen=True)
class Hold:
    location_id: uuid.UUID
    item_id: uuid.UUID
    qty: Decimal  # in the item's base unit
    lot_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    status_id: uuid.UUID | None = None  # None: AVAILABLE
    pool_id: uuid.UUID | None = None  # None: the unit's own, else the default (CR-101)
    grade_id: uuid.UUID | None = None


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


@transaction.atomic
def reserve(
    actor: User | None,
    organization: Organization,
    holds: Sequence[Hold],
    *,
    source_doc_type: str = "",
    source_doc_id: uuid.UUID | None = None,
    expires_at: datetime | None = None,
    remarks: str = "",
) -> list[StockReservation]:
    """All of them or none: 422 `insufficient_stock` when a balance has less free than asked."""
    statuses = {x.pk: x for x in selectors.statuses(organization)}
    available = next(x for x in statuses.values() if x.code == "AVAILABLE")
    locations = {
        x.pk: x for x in warehouse_selectors.locations(organization).filter(pk__in={h.location_id for h in holds})
    }
    items = {x.pk: x for x in Item.objects.filter(organization=organization, pk__in={h.item_id for h in holds})}
    lots = dict(
        selectors.lots(organization).filter(pk__in={h.lot_id for h in holds if h.lot_id}).values_list("pk", "item_id")
    )
    units = dict(
        selectors.units(organization)
        .filter(pk__in={h.unit_id for h in holds if h.unit_id})
        .values_list("pk", "item_id")
    )
    dimensions = Resolver(organization, [h.unit_id for h in holds])
    changes: dict[tuple, Decimal] = defaultdict(Decimal)
    rows = []
    for number, hold in enumerate(holds):
        field = f"lines[{number}]"
        location, item = locations.get(hold.location_id), items.get(hold.item_id)
        status = statuses.get(hold.status_id) if hold.status_id else available
        if location is None or item is None or status is None:
            raise NotFoundError()
        for pk, found in ((hold.lot_id, lots), (hold.unit_id, units)):
            if pk is not None and found.get(pk) != item.pk:
                raise NotFoundError()
        if not status.available_for_issue:
            raise _invalid(f"{field}.status", "This status cannot be reserved.", "এই অবস্থা সংরক্ষণ করা যায় না।")
        if item.tracking_mode == Tracking.LOT and hold.lot_id is None:
            raise _invalid(f"{field}.lot", "Choose the lot.", "লট বেছে নিন।", "required")
        if item.tracking_mode == Tracking.SERIALIZED and (hold.unit_id is None or hold.qty != 1):
            raise _invalid(f"{field}.unit", "Choose the unit; one per line.", "ইউনিট বেছে নিন; প্রতি লাইনে একটি।")
        if not hold.qty > 0:
            raise _invalid(f"{field}.qty", "The quantity is above zero.", "পরিমাণ শূন্যের বেশি।")
        pool_id, grade_id = dimensions(hold.pool_id, hold.grade_id, hold.unit_id)
        rows.append(
            StockReservation(
                organization=organization, warehouse_id=location.warehouse_id, location=location, item=item,
                lot_id=hold.lot_id, unit_id=hold.unit_id, status=status, qty=hold.qty,
                pool_id=pool_id, grade_id=grade_id,
                source_doc_type=source_doc_type, source_doc_id=source_doc_id, expires_at=expires_at, remarks=remarks,
                created_by=actor, updated_by=actor,
            )
        )  # fmt: skip
    for row in rows:
        changes[key_of(row)] += row.qty
    change_reserved(organization, changes, actor)
    made = StockReservation.objects.bulk_create(rows)
    for row in made:
        audit.record(actor, "inventory.reservation.created", row, {"after": {"qty": str(row.qty)}})
    return made


def _end(actor: User | None, row: StockReservation, state: str) -> None:
    """Give back what is left of a locked ACTIVE reservation."""
    left = row.qty - row.used
    change_reserved(row.organization, {key_of(row): -left}, actor)
    row.state, row.updated_by = state, actor
    row.save(update_fields=["state", "updated_by", "updated_at"])
    audit.record(actor, f"inventory.reservation.{state.lower()}", row, {"after": {"given_back": str(left)}})


def _active(organization: Organization, **filters: object) -> list[StockReservation]:
    return list(
        StockReservation.objects.for_org(organization)
        .select_for_update(of=("self",))
        .select_related("organization")
        .filter(state=ReservationState.ACTIVE, **filters)
        .order_by("id")
    )


@transaction.atomic
def release(actor: User | None, organization: Organization, pk: uuid.UUID) -> StockReservation:
    """409 when it is no longer active."""
    rows = _active(organization, pk=pk)
    if not rows:
        if StockReservation.objects.for_org(organization).filter(pk=pk).exists():
            raise InvalidState()
        raise NotFoundError()
    _end(actor, rows[0], ReservationState.RELEASED)
    return rows[0]


@transaction.atomic
def release_for(actor: User | None, organization: Organization, source_doc_type: str, source_doc_id: uuid.UUID) -> None:
    """Everything a document still holds."""
    for row in _active(organization, source_doc_type=source_doc_type, source_doc_id=source_doc_id):
        _end(actor, row, ReservationState.RELEASED)


def expire_due(now: datetime | None = None) -> int:
    """Release what has passed its expiry, one transaction each."""
    now = now or timezone.now()
    due = StockReservation.objects.filter(state=ReservationState.ACTIVE, expires_at__lt=now)
    done = 0
    for pk, organization_id in list(due.values_list("pk", "organization_id")):
        with transaction.atomic():
            organization = Organization.objects.get(pk=organization_id)
            for row in _active(organization, pk=pk, expires_at__lt=now):
                _end(None, row, ReservationState.EXPIRED)
                done += 1
    return done
