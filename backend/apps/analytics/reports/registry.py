"""Every report the system can run. 8.3 ships one; the pack is 8.5."""

from __future__ import annotations

from .base import ReportDefinition

REPORTS: dict[str, ReportDefinition] = {}

# FUTURE(10.3): procurement reports. Each registers its definitions like these.
# the order of the list on screen (docs/modules/analytics.md)
ORDER = (
    "stock_balance", "stock_valuation", "item_ledger", "movement_register", "receipts_register", "issues_register",
    "transfers", "low_stock", "near_expiry", "held_stock", "slow_moving", "stock_ageing", "opening_statement",
    "requisitions_outstanding", "requisitions_issued", "entitlement_usage",
    "custody_outstanding", "custody_overdue", "user_activity", "audit_trail",
)  # fmt: skip


def ordered() -> list[ReportDefinition]:
    return sorted(REPORTS.values(), key=lambda d: ORDER.index(d.code) if d.code in ORDER else len(ORDER))


def register(*definitions: ReportDefinition) -> None:
    for definition in definitions:
        REPORTS[definition.code] = definition
