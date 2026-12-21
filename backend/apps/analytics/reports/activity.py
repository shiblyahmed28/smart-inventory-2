"""The standard report pack (8.5): who did what. Both read the audit log and need it for the whole organization."""

from __future__ import annotations

import json
from typing import Any

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Count, F, Max

from apps.inventory.report_selectors import Mapped
from core.audit import selectors as audit

from .base import DATETIME, NUMBER, Column, Filter, ReportDefinition, ReportQuery
from .common import DATE_FROM, DATE_TO
from .registry import register

AUDIT_VIEW = "audit.log.view"
AUDIT_ACCESS = {"ORG_ADMIN": ("view", "export_pdf", "export_xlsx", "export_csv"), "AUDITOR": ("view",)}
SEARCH = Filter("search", "Person, action or record", "ব্যক্তি, কাজ বা রেকর্ড", "text")


def _entries(query: ReportQuery) -> Any:
    return audit.audit_between(
        query.organization,
        query.filters.get("date_from"),
        query.filters.get("date_to"),
        query.filters.get("search") or "",
    )


def _person(row: dict[str, Any]) -> str:
    return row["display_name"] or row["username"] or "SYSTEM"


def _activity(query: ReportQuery) -> Mapped:
    found = (
        _entries(query)
        .values("actor_id", "action", username=F("actor__username"), display_name=F("actor__display_name"))
        .annotate(times=Count("pk"), last_at=Max("at"))
        .order_by("actor__username", "action")
    )
    return Mapped(found, lambda rows: [{**row, "person": _person(row)} for row in rows])


def _changed(row: dict[str, Any]) -> dict[str, Any]:
    changed = json.dumps(row["changes"], ensure_ascii=False, cls=DjangoJSONEncoder)
    return {**row, "person": _person(row), "changed": changed}


def _trail(query: ReportQuery) -> Mapped:
    """Paged by the database: a year of the log is never all in memory for one page."""
    found = _entries(query).values(
        "at",
        "action",
        "object_type",
        "object_repr",
        "changes",
        "ip",
        username=F("actor__username"),
        display_name=F("actor__display_name"),
    )
    return Mapped(found, lambda rows: [_changed(row) for row in rows])


register(
    ReportDefinition(
        code="user_activity",
        en="User activity",
        bn="ব্যবহারকারীর কার্যকলাপ",
        rows=_activity,
        supports_combined=False,
        warehouse_based=False,
        data_permission=AUDIT_VIEW,
        columns=(
            Column("person", "Person", "ব্যক্তি"),
            Column("action", "Action", "কাজ"),
            Column("times", "Times", "বার", NUMBER),
            Column("last_at", "Last", "সর্বশেষ", DATETIME),
        ),
        filters=(DATE_FROM, DATE_TO, SEARCH),
        default_access=AUDIT_ACCESS,
    ),
    ReportDefinition(
        code="audit_trail",
        en="Audit trail",
        bn="অডিট ট্রেইল",
        rows=_trail,
        supports_combined=False,
        warehouse_based=False,
        data_permission=AUDIT_VIEW,
        default_days=7,
        columns=(
            Column("date", "Date", "তারিখ", DATETIME, source="at"),
            Column("person", "Person", "ব্যক্তি"),
            Column("action", "Action", "কাজ"),
            Column("object_type", "Record type", "রেকর্ডের ধরন"),
            Column("object", "Record", "রেকর্ড", source="object_repr"),
            Column("changes", "Changes", "পরিবর্তন", source="changed"),
            Column("ip", "Address", "ঠিকানা", default=False),
        ),
        filters=(DATE_FROM, DATE_TO, SEARCH),
        default_access=AUDIT_ACCESS,
    ),
)
