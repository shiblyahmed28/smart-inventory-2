"""Custody reports (9.6): what people hold, and what is late."""

from __future__ import annotations

from typing import Any

from apps.workflow import report_selectors as rows

from .base import DATE, DATETIME, NUMBER, QUANTITY, Column, ReportDefinition, ReportQuery
from .common import ALL, CATEGORY, ITEM_SEARCH, VIEW_ONLY, item_columns, warehouse_columns
from .registry import register

MANAGE = "workflow.custody.manage"
ACCESS = {"ORG_ADMIN": ALL, "STORE_INCHARGE": ALL, "SUPERVISOR": ALL, "AUDITOR": VIEW_ONLY}


def _custody(overdue: bool) -> Any:
    def run(query: ReportQuery) -> Any:
        return rows.custody(query.organization, query.warehouse_ids, query.filters, overdue=overdue)

    return run


COLUMNS = (
    Column("holder", "Holder", "ধারক", bilingual=True),
    *warehouse_columns(),
    *item_columns(),
    Column("oid", "OID", "OID"),
    Column("outstanding", "With holder", "ধারকের কাছে", QUANTITY),
    Column("number", "Issue", "প্রদান নং"),
    Column("received_at", "Since", "যেদিন থেকে", DATETIME),
    Column("due_date", "Due", "ফেরতের তারিখ", DATE),
    Column("days_over", "Days over", "অতিরিক্ত দিন", NUMBER),
)

register(
    *(
        ReportDefinition(
            code=code,
            en=en,
            bn=bn,
            rows=_custody(overdue),
            columns=COLUMNS,
            filters=(CATEGORY, ITEM_SEARCH),
            supports_combined=False,
            data_permission=MANAGE,
            default_access=ACCESS,
        )
        for code, en, bn, overdue in (
            ("custody_outstanding", "Items in custody", "হেফাজতে থাকা পণ্য", False),
            ("custody_overdue", "Overdue custody", "সময় পার হওয়া হেফাজত", True),
        )
    )
)
