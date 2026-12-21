"""Running and exporting reports (8.3): one path for the screen, the files and the background job."""

from __future__ import annotations

import base64
import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.core import signing
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.masterdata import selectors as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.digits import bangla_digits
from core.common.exceptions import NotFoundError, PermissionDeniedError, ValidationFailed
from core.files import selectors as files
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope
from core.settings_registry import selectors as settings_registry

from ..models import ExecutionStatus, ExportFormat, ReportExecution
from ..report_access import Access
from ..reports import REPORTS, Column, ReportDefinition, ReportQuery, render

logger = logging.getLogger(__name__)

SALT = "analytics.report-download"
ROWS_PER_PDF_PAGE = 30
MAX_PDF_ROWS = 20_000  # beyond this a PDF is unreadable and costs more memory than a worker has
MAX_XLSX_ROWS = 500_000
NAMED_WAREHOUSES = 12
CONTENT_TYPES = {
    ExportFormat.PDF: "application/pdf",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ExportFormat.CSV: "text/csv; charset=utf-8",
}
WRITERS = {ExportFormat.PDF: render.to_pdf, ExportFormat.XLSX: render.to_xlsx, ExportFormat.CSV: render.to_csv}


def invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def definition_of(code: str) -> ReportDefinition:
    found = REPORTS.get(code)
    if found is None:
        raise NotFoundError()
    return found


@dataclass(frozen=True)
class Prepared:
    """A request checked against what the person may do."""

    definition: ReportDefinition
    query: ReportQuery
    columns: tuple[Column, ...]
    chosen: tuple[uuid.UUID, ...]  # warehouses the person named; empty means all in reach


def _period(definition: ReportDefinition, filters: dict[str, Any]) -> None:
    """Dates as dates, with the report's default period when none is given."""
    if not any(spec.type == "date" for spec in definition.filters):
        return
    for key in ("date_from", "date_to"):
        if isinstance(filters.get(key), str):
            filters[key] = date.fromisoformat(filters[key])
    date_to: date = filters.get("date_to") or timezone.localdate()
    date_from: date = filters.get("date_from") or date_to - timedelta(days=definition.default_days - 1)
    if date_from > date_to:
        raise invalid("filters.date_from", "The period runs forwards.", "সময়সীমা সামনের দিকে যায়।")
    filters["date_from"], filters["date_to"] = date_from, date_to


def plain_filters(filters: Mapping[str, Any]) -> dict[str, Any]:
    """As JSON keeps them."""
    return {
        k: str(v) if isinstance(v, uuid.UUID) else v.isoformat() if isinstance(v, date) else v
        for k, v in filters.items()
        if v not in (None, "")
    }


def offered(access: Access, definition: ReportDefinition, warehouse_ids: set[uuid.UUID]) -> list[Column]:
    """The columns that may be chosen: money only when the person may see it for every warehouse counted."""
    held: dict[str, bool] = {}
    found = []
    for column in definition.columns:
        permission = column.permission
        if permission and permission not in held:
            granted = effective_scope(access.actor, access.organization, permission).granted
            held[permission] = granted and access.permitted(permission, warehouse_ids) == warehouse_ids
        if not permission or held[permission]:
            found.append(column)
    return found


def prepare(access: Access, code: str, params: Mapping[str, Any], action: str = "view") -> Prepared:
    """403 without the action on this report, 404 for a warehouse or category outside it, 400 for a bad choice."""
    definition = definition_of(code)
    if not access.may(definition, "view") or not access.may(definition, action):
        raise PermissionDeniedError(
            "Your roles do not allow this on this report.",
            message_bn="আপনার ভূমিকায় এই প্রতিবেদনে এই কাজের অনুমতি নেই।",
        )
    reach = access.warehouses_for(definition, action)
    filters = dict(params.get("filters") or {})
    asked = {uuid.UUID(str(x)) for x in filters.pop("warehouses", None) or ()}
    if asked - reach:
        raise NotFoundError()
    warehouse_ids = asked or reach

    known = {f.key for f in definition.filters}
    if set(filters) - known:
        raise invalid("filters", "This report does not have that filter.", "এই প্রতিবেদনে সেই ফিল্টার নেই।")
    if filters.get("category"):
        category = uuid.UUID(str(filters["category"]))
        if not masterdata.categories(access.organization).filter(pk=category).exists():
            raise NotFoundError()
        filters["category"] = category
    if filters.get("item"):
        item = uuid.UUID(str(filters["item"]))
        if not masterdata.items(access.organization).filter(pk=item).exists():
            raise NotFoundError()
        filters["item"] = item
    for spec in definition.filters:
        if spec.required and not filters.get(spec.key):
            raise invalid(f"filters.{spec.key}", f"Choose the {spec.en.lower()}.", f"{spec.bn} বেছে নিন।", "required")
    _period(definition, filters)
    combined = params.get("mode", "separate") == "combined"
    if combined and not definition.supports_combined:
        raise invalid("mode", "This report cannot be combined.", "এই প্রতিবেদন একত্র করা যায় না।")

    available = {c.key: c for c in offered(access, definition, warehouse_ids)}
    named: Sequence[str] = params.get("columns") or [k for k, c in available.items() if c.default]
    if params.get("columns"):
        unknown = [key for key in named if key not in available]
        if unknown:
            raise invalid(
                "columns",
                f"Not a column you can choose: {', '.join(unknown)}.",
                f"এই কলাম বেছে নেওয়া যায় না: {', '.join(unknown)}।",
            )
    wanted = set(named)
    # the definition's order, whatever order the choice arrived in
    columns = tuple(c for k, c in available.items() if k in wanted and not (combined and c.per_warehouse))
    if not columns:
        raise invalid("columns", "Choose at least one column.", "অন্তত একটি কলাম বেছে নিন।", "required")
    query = ReportQuery(access.organization, tuple(sorted(warehouse_ids)), filters, combined)
    return Prepared(definition, query, columns, tuple(sorted(asked)))


def totals_of(rows: Any, columns: Sequence[Column]) -> list[Any] | None:
    """The sums of the columns that add up, over the given rows; nothing when there is none."""
    if not any(c.total for c in columns):
        return None
    sums: list[Any] = [None] * len(columns)
    rows = list(rows)
    for n, column in enumerate(columns):
        if column.total:
            source = column.source or column.key
            sums[n] = sum((row[source] or Decimal(0) for row in rows), Decimal(0))
    return sums


def cells(row: Mapping[str, Any], columns: Sequence[Column], language: str) -> list[Any]:
    return [column.value(row, language) for column in columns]


def _warehouse_names(organization: Organization, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    return dict(warehouses.warehouses(organization).filter(pk__in=ids).order_by("code").values_list("pk", "code"))


def _logo(organization: Organization) -> str:
    found = files.organization_logo(organization)
    if found is None:
        return ""
    try:
        with files.open_file(found) as handle:
            data = handle.read()
    except NotFoundError:  # the report is worth more than its picture
        return ""
    return f"data:{found.content_type};base64,{base64.b64encode(data).decode()}"


def _listed(codes: list[str], bn: bool) -> str:
    """The warehouses of the header: by code while they can be read at a glance, else how many."""
    if len(codes) <= NAMED_WAREHOUSES:
        return ", ".join(codes) or "-"
    return f"{bangla_digits(str(len(codes)))}টি গুদাম" if bn else f"{len(codes)} warehouses"


def document(actor: User, prepared: Prepared, rows: list[dict[str, Any]], language: str) -> render.Document:
    """Header, summary and rows of one export, cut to the chosen columns."""
    definition, query, columns = prepared.definition, prepared.query, prepared.columns
    organization = query.organization
    bn = language == "bn"
    codes = _warehouse_names(organization, query.warehouse_ids)
    shown = settings_registry.number_display(organization)

    def line(row: dict[str, Any]) -> list[Any]:  # document numbers as their series shows them
        return [shown(x) if isinstance(x, str) else x for x in cells(row, columns, language)]

    if query.combined or "warehouse_key" not in (rows[0] if rows else {}):
        sections = [render.Section("", [line(row) for row in rows])]
    else:
        by_warehouse: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for row in rows:
            by_warehouse.setdefault(row["warehouse_key"], []).append(row)
        sections = []
        for found in by_warehouse.values():
            name = (bn and found[0].get("warehouse_name_bn")) or found[0].get("warehouse_name_en")
            sections.append(
                render.Section(
                    f"{found[0]['warehouse_code']} · {name}",
                    [line(row) for row in found],
                    totals_of(found, columns),
                )
            )

    when = timezone.localtime().strftime("%d-%m-%Y %H:%M")
    summary = []
    if definition.warehouse_based:
        summary.append(("গুদাম" if bn else "Warehouses", _listed(list(codes.values()), bn)))
    if definition.supports_combined:
        mode = ("একত্রিত" if bn else "Combined") if query.combined else ("গুদামভিত্তিক" if bn else "By warehouse")
        summary.append(("ধরন" if bn else "Mode", mode))
    for spec in definition.filters:
        value = query.filters.get(spec.key)
        if not value:
            continue
        if spec.type == "item":
            item = masterdata.items(organization).get(pk=value)
            value = f"{item.code} · {(bn and item.name_bn) or item.name_en}"
        elif spec.type == "date":
            value = value.strftime("%d-%m-%Y")
            value = bangla_digits(value) if bn else value
        elif spec.type == "days":
            value = bangla_digits(str(value)) if bn else value
        elif spec.type == "choice":
            value = next((b if bn else e for v, e, b in spec.choices if v == value), value)
        elif spec.type == "category":
            category = masterdata.categories(organization).get(pk=value)
            value = (bn and category.name_bn) or category.name_en
        summary.append((spec.bn if bn else spec.en, str(value)))
    summary.append(("তৈরি" if bn else "Made", bangla_digits(when) if bn else when))
    summary.append(("তৈরি করেছেন" if bn else "Made by", actor.display_name or actor.username))
    return render.Document(
        language=language,
        title=definition.title(language),
        organization=(bn and organization.name_bn) or organization.name_en,
        address=organization.legal_name,
        logo=_logo(organization),
        summary=summary,
        columns=list(columns),
        sections=sections,
        totals=totals_of(rows, columns),
        ft_in=frozenset(masterdata.ft_in_unit_codes(organization)),
    )


def _params(prepared: Prepared) -> dict[str, Any]:
    filters = plain_filters(prepared.query.filters)
    if prepared.chosen:
        filters["warehouses"] = [str(x) for x in prepared.chosen]
    return {
        "columns": [c.key for c in prepared.columns],
        "mode": "combined" if prepared.query.combined else "separate",
        "filters": filters,
    }


def is_large(organization: Organization, fmt: str, rows: int) -> bool:
    if rows > settings_registry.get("analytics.report_async_rows", org=organization):
        return True
    pages = settings_registry.get("analytics.report_pdf_pages", org=organization)
    return fmt == ExportFormat.PDF and rows > pages * ROWS_PER_PDF_PAGE


def _file_name(definition: ReportDefinition, fmt: str) -> str:
    return f"{definition.code}-{timezone.localtime():%Y%m%d-%H%M}.{fmt}"


def _write(actor: User, prepared: Prepared, fmt: str, language: str) -> tuple[bytes, int]:
    rows = list(prepared.definition.rows(prepared.query))
    return WRITERS[ExportFormat(fmt)](document(actor, prepared, rows, language)), len(rows)


@dataclass(frozen=True)
class Export:
    execution: ReportExecution
    content: bytes | None  # None: queued, the file comes later


@transaction.atomic
def export(
    actor: User, organization: Organization, code: str, params: Mapping[str, Any], fmt: str, language: str
) -> Export:
    """A small report is written now and returned; a large one is queued. Both are recorded and audited."""
    action = f"export_{fmt}"
    prepared = prepare(Access(actor, organization), code, params, action)
    rows = prepared.definition.rows(prepared.query)
    count = len(rows) if isinstance(rows, list) else rows.count()
    ceiling = {ExportFormat.PDF: MAX_PDF_ROWS, ExportFormat.XLSX: MAX_XLSX_ROWS}.get(ExportFormat(fmt))
    if ceiling and count > ceiling:
        raise invalid(
            "format",
            f"Too many rows for this format ({count}). Narrow the filters or export CSV.",
            "এই ফরম্যাটের জন্য সারি অনেক বেশি। ফিল্টার সীমিত করুন অথবা CSV নিন।",
            "too_many_rows",
        )
    later = is_large(organization, fmt, count)
    execution = ReportExecution.objects.create(
        organization=organization,
        user=actor,
        report_code=code,
        format=fmt,
        language=language,
        params=_params(prepared),
        warehouse_ids=[str(x) for x in prepared.query.warehouse_ids],
        status=ExecutionStatus.QUEUED if later else ExecutionStatus.DONE,
        row_count=count,
        file_name=_file_name(prepared.definition, fmt),
        finished_at=None if later else timezone.now(),
        created_by=actor,
        updated_by=actor,
    )
    audit.record(
        actor,
        "analytics.report.exported",
        execution,
        {"report": [None, code], "format": [None, fmt], "params": [None, execution.params]},
    )
    if later:
        from ..tasks import run_report

        transaction.on_commit(lambda: run_report.delay(str(execution.pk), actor_id=str(actor.pk)))
        return Export(execution, None)
    content, _ = _write(actor, prepared, fmt, language)
    return Export(execution, content)


def _still_allowed(execution: ReportExecution, actor: User) -> Prepared:
    """The same request, checked again as things stand now. A warehouse that has been taken away since, or a column
    no longer allowed, refuses the whole run."""
    filters = dict(execution.params.get("filters") or {})
    filters["warehouses"] = execution.warehouse_ids
    params = {**execution.params, "filters": filters}
    access = Access(actor, execution.organization)
    action = f"export_{execution.format}"
    prepared = prepare(access, execution.report_code, params, action)
    if execution.warehouse_ids:
        return prepared
    # nothing was in reach when it was asked for: keep it that way
    query = ReportQuery(prepared.query.organization, (), prepared.query.filters, prepared.query.combined)
    return Prepared(prepared.definition, query, prepared.columns, ())


ABANDONED_AFTER = timedelta(hours=1)  # no export takes this long


def close_abandoned() -> int:
    """Exports a crashed worker left RUNNING are marked failed, so their owner is told."""
    limit = timezone.now() - ABANDONED_AFTER
    with transaction.atomic():
        stale = list(
            ReportExecution.objects.select_for_update(skip_locked=True).filter(
                status=ExecutionStatus.RUNNING, updated_at__lt=limit
            )
        )
        for execution in stale:
            execution.status, execution.failure = ExecutionStatus.FAILED, "error"
            execution.finished_at = timezone.now()
            execution.save(update_fields=["status", "failure", "finished_at", "updated_at"])
            events.publish(
                "analytics.report.failed", organization_id=execution.organization_id, execution_id=execution.pk
            )
    return len(stale)


def run_queued(execution_id: str) -> ExecutionStatus:
    """The background job. Safe to deliver twice: only a queued execution is claimed."""
    with transaction.atomic():
        execution = (
            ReportExecution.objects.select_for_update(of=("self",))
            .select_related("organization", "user")
            .filter(pk=uuid.UUID(execution_id))
            .first()
        )
        if execution is None:
            return ExecutionStatus.FAILED
        if execution.status != ExecutionStatus.QUEUED:
            return ExecutionStatus(execution.status)
        execution.status = ExecutionStatus.RUNNING
        execution.save(update_fields=["status", "updated_at"])

    key = ""
    try:
        if not execution.user.is_active or not execution.organization.is_active:
            raise PermissionDeniedError()
        prepared = _still_allowed(execution, execution.user)
        content, count = _write(execution.user, prepared, execution.format, execution.language)
        key = f"{execution.organization_id}/reports/{uuid.uuid4().hex}.{execution.format}"
        files.storage().save(key, content)
        status, failure = ExecutionStatus.DONE, ""
    except (PermissionDeniedError, NotFoundError, ValidationFailed):
        status, failure, count = ExecutionStatus.FAILED, "not_allowed", 0
    except Exception:
        logger.exception("report failed", extra={"execution": execution_id})
        status, failure, count = ExecutionStatus.FAILED, "error", 0

    with transaction.atomic():
        execution.status, execution.failure, execution.file = status, failure, key
        execution.row_count = count if status == ExecutionStatus.DONE else execution.row_count
        execution.finished_at = timezone.now()
        execution.save(update_fields=["status", "failure", "file", "row_count", "finished_at", "updated_at"])
        events.publish(
            "analytics.report.ready" if status == ExecutionStatus.DONE else "analytics.report.failed",
            organization_id=execution.organization_id,
            execution_id=execution.pk,
        )
    return status


def _downloadable(actor: User, execution: ReportExecution) -> None:
    """The file only goes to somebody who could make it now."""
    if execution.status != ExecutionStatus.DONE or not execution.file:
        raise NotFoundError()
    try:
        _still_allowed(execution, actor)
    except (PermissionDeniedError, ValidationFailed):
        raise NotFoundError() from None


@transaction.atomic
def issue_download_url(actor: User, execution: ReportExecution) -> str:
    _downloadable(actor, execution)
    audit.record(actor, "analytics.report.download_link_issued", execution)
    token = signing.dumps({"e": str(execution.pk), "u": str(actor.pk)}, salt=SALT)
    return reverse("report-download", kwargs={"token": token})


def redeem(token: str) -> tuple[ReportExecution, bytes]:
    """A bad, expired or no longer authorized link is a plain 404."""
    from django.conf import settings

    try:
        payload = signing.loads(token, salt=SALT, max_age=settings.ATTACHMENT_URL_SECONDS)
        execution_id, user_id = uuid.UUID(payload["e"]), uuid.UUID(payload["u"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise NotFoundError() from None
    actor = User.objects.filter(pk=user_id, is_active=True).first()
    execution = (
        ReportExecution.objects.select_related("organization")
        .filter(pk=execution_id, user_id=user_id, organization__is_active=True)
        .first()
    )
    if actor is None or execution is None:
        raise NotFoundError()
    _downloadable(actor, execution)
    with files.storage().open(execution.file) as handle:
        return execution, handle.read()
