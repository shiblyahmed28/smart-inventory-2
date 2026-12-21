"""Month-end snapshots (8.6, B17): the stock of a finished month, worked out from the ledger and kept for good."""

from __future__ import annotations

import logging
import uuid
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.inventory import report_selectors as ledger
from core.audit import services as audit
from core.common import events
from core.common.exceptions import ConflictError, ValidationFailed
from core.organizations import selectors as organizations
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_registry

from ..models import MonthlySnapshot, SnapshotLine, SnapshotPlace

logger = logging.getLogger(__name__)

READY_EVENT = "inventory.monthly_snapshot_ready"
DAY_SETTING = "analytics.monthly_snapshot_day"


def month_of(day: date) -> tuple[date, date]:
    """(first, last) day of the month `day` is in."""
    first = day.replace(day=1)
    return first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def previous_month(today: date) -> tuple[date, date]:
    return month_of(today.replace(day=1) - timedelta(days=1))


def take(organization: Organization, month: date, *, announce: bool = False) -> MonthlySnapshot:
    """The snapshot of the month `month` is in. Once only: a second run is refused."""
    first, last = month_of(month)
    today = timezone.localdate()
    if last >= today:
        raise ValidationFailed(
            "Only a finished month can be snapshotted.", message_bn="শুধু শেষ হওয়া মাসের স্ন্যাপশট নেওয়া যায়।"
        )
    exists = ConflictError("This month already has its snapshot.", message_bn="এই মাসের স্ন্যাপশট আগেই নেওয়া হয়েছে।")
    if MonthlySnapshot.objects.for_org(organization).filter(period_start=first).exists():
        raise exists
    try:
        with transaction.atomic():
            lines, places = ledger.period_ledger(organization, first, last)
            # what is reserved now is what was reserved at month end only if this is the month just ended
            reserved = ledger.reserved_by_line(organization) if (first, last) == previous_month(today) else None
            snapshot = MonthlySnapshot.objects.create(
                organization=organization, period_start=first, period_end=last, taken_at=timezone.now()
            )
            made: dict[ledger.LineKey, SnapshotLine] = {}
            for key, figures in lines.items():
                if not any(figures.values()):
                    continue
                warehouse, item, lot = key
                made[key] = SnapshotLine(
                    organization=organization, snapshot=snapshot, warehouse_id=warehouse, item_id=item, lot_id=lot,
                    reserved_qty=None if reserved is None else reserved.get(key, 0), **figures,
                )  # fmt: skip
            SnapshotLine.objects.bulk_create(made.values(), batch_size=1000)
            SnapshotPlace.objects.bulk_create(
                [
                    SnapshotPlace(organization=organization, line=made[key], location_id=location, qty=qty)
                    for (key, location), qty in places.items()
                    if key in made
                ],
                batch_size=1000,
            )
            audit.record(
                None,
                "analytics.snapshot.taken",
                snapshot,
                audit.diff({}, {"period_start": first.isoformat(), "lines": len(made)}),
            )
            if announce:
                events.publish(READY_EVENT, organization_id=organization.pk, snapshot_id=snapshot.pk)
    except IntegrityError:
        raise exists from None
    return snapshot


def run_due(today: date | None = None) -> list[uuid.UUID]:
    """What the nightly beat does: from the set day of the month on, take last month's snapshot of every organization
    that has none yet (so a night the server was off is made up for), and announce it."""
    today = today or timezone.localdate()
    taken = []
    first, _ = previous_month(today)
    for organization in organizations.active_organizations():
        if today.day < int(settings_registry.get(DAY_SETTING, org=organization)):
            continue
        if MonthlySnapshot.objects.for_org(organization).filter(period_start=first).exists():
            continue
        try:
            taken.append(take(organization, first, announce=True).pk)
        except Exception:  # one organization's trouble must not stop the others
            logger.exception("monthly snapshot failed", extra={"organization_id": str(organization.pk)})
    return taken
