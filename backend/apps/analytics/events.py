"""What the report engine tells people: their background report is ready, or could not be made."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from core.notifications.registry import DefaultRule, EventContext, EventTypeDef, Text, register

from .models import MonthlySnapshot, ReportExecution
from .reports import REPORTS
from .services import statements
from .services.snapshots import READY_EVENT

VARIABLES = ("report_name_en", "report_name_bn", "format", "organization_name", "recipient_name")


def _context(payload: Mapping[str, Any]) -> EventContext | None:
    execution = ReportExecution.objects.filter(
        pk=uuid.UUID(str(payload["execution_id"])), organization_id=uuid.UUID(str(payload["organization_id"]))
    ).first()
    definition = REPORTS.get(execution.report_code) if execution else None
    if execution is None or definition is None:
        return None
    return EventContext(
        data={"report_name_en": definition.en, "report_name_bn": definition.bn, "format": execution.format.upper()},
        subject_user_id=execution.user_id,
        link="/reports/history",
    )


def _event(code: str, names: tuple[str, str], en: Text, bn: Text) -> EventTypeDef:
    return EventTypeDef(
        code=code,
        name_en=names[0],
        name_bn=names[1],
        build=_context,
        subject_only=True,
        variables=VARIABLES,
        default_rule=DefaultRule(("IN_APP",), {"event_user": True}),
        templates={"en": en, "bn": bn},
    )


register(
    _event(
        "analytics.report.ready",
        ("Report ready", "প্রতিবেদন প্রস্তুত"),
        Text("Your report is ready: {{ report_name_en }}", "{{ report_name_en }} ({{ format }}) is ready to download."),
        Text(
            "আপনার প্রতিবেদন প্রস্তুত: {{ report_name_bn }}",
            "{{ report_name_bn }} ({{ format }}) ডাউনলোডের জন্য প্রস্তুত।",
        ),
    ),
    _event(
        "analytics.report.failed",
        ("Report failed", "প্রতিবেদন তৈরি হয়নি"),
        Text(
            "Your report was not made: {{ report_name_en }}", "{{ report_name_en }} ({{ format }}) could not be made."
        ),
        Text(
            "আপনার প্রতিবেদন তৈরি হয়নি: {{ report_name_bn }}", "{{ report_name_bn }} ({{ format }}) তৈরি করা যায়নি।"
        ),
    ),
)


def _month_context(payload: Mapping[str, Any]) -> EventContext | None:
    snapshot = MonthlySnapshot.objects.filter(
        pk=uuid.UUID(str(payload["snapshot_id"])), organization_id=uuid.UUID(str(payload["organization_id"]))
    ).first()
    if snapshot is None:
        return None
    return EventContext(
        data={"month_en": statements.month_name(snapshot, "en"), "month_bn": statements.month_name(snapshot, "bn")},
        link="/reports/snapshots",
    )


register(
    EventTypeDef(
        code=READY_EVENT,
        name_en="Monthly stock statement",
        name_bn="মাসিক মজুত বিবরণী",
        build=_month_context,
        permission=statements.SNAPSHOT_VIEW,
        attachments=statements.attachments,
        variables=("month_en", "month_bn", "organization_name", "recipient_name"),
        default_rule=DefaultRule(("EMAIL", "IN_APP"), {"roles": ["ORG_ADMIN", "STORE_INCHARGE", "MANAGEMENT"]}),
        templates={
            "en": Text(
                "Stock statement for {{ month_en }}: {{ organization_name }}",
                "The stock statement for {{ month_en }} is ready. It covers the warehouses you are responsible for.",
            ),
            "bn": Text(
                "{{ month_bn }} মাসের মজুত বিবরণী: {{ organization_name }}",
                "{{ month_bn }} মাসের মজুত বিবরণী প্রস্তুত। আপনার দায়িত্বের গুদামগুলো এতে আছে।",
            ),
        },
    )
)
