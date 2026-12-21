"""Requisition reports (9.4): what is owed, what became of requests, and how far entitlements are used."""

from __future__ import annotations

from typing import Any

from apps.workflow import report_selectors as rows

from .base import DATE as DATE_TYPE
from .base import DATETIME, QUANTITY, Column, ReportDefinition, ReportQuery
from .common import ALL, CATEGORY, DATE_FROM, DATE_TO, ITEM_SEARCH, VIEW_ONLY, item_columns, warehouse_columns
from .registry import register

# who sees requisitions of a warehouse at all; the role's report access decides who reads them as a report
VIEW = "workflow.requisition.view"
ACCESS = {
    "ORG_ADMIN": ALL,
    "STORE_INCHARGE": ALL,
    "SUPERVISOR": ALL,
    "MANAGEMENT": ALL,
    "AUDITOR": VIEW_ONLY,
}


def _outstanding(query: ReportQuery) -> Any:
    return rows.outstanding(query.organization, query.warehouse_ids, query.filters)


def _issued(query: ReportQuery) -> Any:
    return rows.issued_against_asked(query.organization, query.warehouse_ids, query.filters)


def _usage(query: ReportQuery) -> Any:
    return rows.entitlement_usage(query.organization)


COLUMNS = (
    Column("number", "Requisition", "রিকুইজিশন"),
    Column("submitted_at", "Submitted", "জমা", DATETIME),
    Column("requester", "Requester", "অনুরোধকারী"),
    Column("status", "Status", "অবস্থা", bilingual=True),
    *warehouse_columns(),
    *item_columns(),
    Column("asked", "Asked", "চাহিদা", QUANTITY),
    Column("approved", "Approved", "অনুমোদিত", QUANTITY),
    Column("issued", "Issued", "ইস্যু", QUANTITY),
    Column("outstanding", "Still to issue", "বাকি", QUANTITY),
)

register(
    ReportDefinition(
        code="requisitions_outstanding",
        en="Outstanding requisitions",
        bn="অনিষ্পন্ন রিকুইজিশন",
        rows=_outstanding,
        columns=COLUMNS,
        filters=(DATE_FROM, DATE_TO, CATEGORY, ITEM_SEARCH),
        supports_combined=False,
        default_days=3 * 366,
        data_permission=VIEW,
        default_access=ACCESS,
    ),
    ReportDefinition(
        code="requisitions_issued",
        en="Issued against requested",
        bn="চাহিদার বিপরীতে ইস্যু",
        rows=_issued,
        columns=COLUMNS,
        filters=(DATE_FROM, DATE_TO, CATEGORY, ITEM_SEARCH),
        supports_combined=False,
        data_permission=VIEW,
        default_access=ACCESS,
    ),
    ReportDefinition(
        code="entitlement_usage",
        en="Entitlement usage",
        bn="প্রাপ্যতার ব্যবহার",
        rows=_usage,
        warehouse_based=False,
        supports_combined=False,
        data_permission="workflow.entitlement.manage",
        default_access={"ORG_ADMIN": ALL},
        columns=(
            Column("rule", "Rule for", "যার জন্য নিয়ম"),
            Column("person", "Person", "ব্যক্তি"),
            Column("what", "Item or category", "পণ্য বা শ্রেণি"),
            Column("period", "Period", "সময়কাল"),
            Column("since", "Since", "শুরু", DATE_TYPE),
            Column("allowed", "Allowed", "প্রাপ্য", QUANTITY),
            Column("used", "Used", "ব্যবহৃত", QUANTITY),
            Column("remaining", "Remaining", "অবশিষ্ট", QUANTITY),
        ),
    ),
)
