"""`manage.py ledger_verify`: rebuild the balances from the movements and compare. Exit code 1 on any difference."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.inventory import selectors


class Command(BaseCommand):
    help = "Compare balances, valuations and FIFO layers with the movements."

    def handle(self, *args: Any, **options: Any) -> None:
        mismatches = selectors.ledger_mismatches()
        for row in mismatches:
            self.stderr.write(
                f"{row.kind} organization={row.organization_id} warehouse={row.warehouse_id} "
                f"location={row.location_id} item={row.item_id} lot={row.lot_id} unit={row.unit_id} "
                f"status={row.status_id} "
                f"pool={row.pool_id} grade={row.grade_id}: movements={row.expected} balance={row.on_hand} "
                f"value_expected={row.expected_value} value={row.value}"
            )
        if mismatches:
            raise CommandError(f"{len(mismatches)} row(s) differ from the ledger.")
        self.stdout.write("Ledger verified: balances, valuations and cost layers agree with the movements.")
