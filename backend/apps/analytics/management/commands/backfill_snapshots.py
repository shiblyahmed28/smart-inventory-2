"""Take the snapshots of past months that have none: `backfill_snapshots --from 2026-09 [--to 2026-11] [--org CODE]`.
Nothing is announced or e-mailed, and a month that has its snapshot is left alone."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from core.common.exceptions import ConflictError
from core.organizations import selectors as organizations

from ...services import snapshots


def _month(value: str) -> date:
    try:
        year, month = value.split("-")
        return date(int(year), int(month), 1)
    except ValueError:
        raise CommandError(f"{value!r} is not a month written as YYYY-MM") from None


class Command(BaseCommand):
    help = "Take the monthly stock snapshots of past months."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--from", dest="first", required=True, help="first month, YYYY-MM")
        parser.add_argument("--to", dest="last", help="last month, YYYY-MM (default: last month)")
        parser.add_argument("--org", help="organization code (default: every active organization)")

    def handle(self, *args: Any, **options: Any) -> None:
        month = _month(options["first"])
        newest = snapshots.previous_month(timezone.localdate())[0]
        last = _month(options["last"]) if options["last"] else newest
        if month > last or last > newest:
            raise CommandError("Give finished months, the first one first.")
        chosen = [o for o in organizations.active_organizations() if options["org"] in (None, o.code)]
        if not chosen:
            raise CommandError("No such organization.")
        while month <= last:
            for organization in chosen:
                try:
                    snapshots.take(organization, month)
                    self.stdout.write(f"{organization.code} {month:%Y-%m}: taken")
                except ConflictError:
                    self.stdout.write(f"{organization.code} {month:%Y-%m}: already there")
            month = snapshots.month_of(month)[1] + timedelta(days=1)
