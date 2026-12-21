"""The month-end snapshots of the demonstration history (8.7). The last one is announced, so its statement e-mails
arrive (in dev: Mailpit)."""

from __future__ import annotations

from datetime import date

from django.utils import timezone

from core.common.seeding import SeedContext, SeedResult, seeder
from core.organizations import selectors as organizations

from .models import MonthlySnapshot
from .services import snapshots


@seeder("snapshots", order=70, story=True)
def seed_snapshots(ctx: SeedContext) -> SeedResult:
    organization = next((o for o in organizations.active_organizations() if o.code == "SPECTRUM-DEMO"), None)
    if organization is None:
        return SeedResult()
    # the three finished months the history covers, oldest first
    months: list[date] = []
    day = timezone.localdate()
    for _ in range(3):
        day = snapshots.previous_month(day)[0]
        months.insert(0, day)
    created = existing = 0
    for first in months:
        if MonthlySnapshot.objects.for_org(organization).filter(period_start=first).exists():
            existing += 1
            continue
        snapshots.take(organization, first, announce=first == months[-1])
        created += 1
    return SeedResult(created=created, existing=existing)
