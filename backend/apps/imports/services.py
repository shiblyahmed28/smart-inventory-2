"""Import jobs (3.5): upload, dry run, commit, discard.

A job is checked by **really running** the same service calls a commit would make, inside a transaction that is rolled
back, so the preview is exactly what a commit does (codes that clash, units that do not convert, a parent category
made earlier in the same file). Nothing is written by a dry run. A commit then runs them for real, either all in one
transaction (ALL_OR_NOTHING) or one row at a time (PER_ROW)."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DataError, IntegrityError, transaction
from django.utils import timezone

from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import (
    ApiError,
    InvalidState,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
    ValidationFailed,
)
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors

from . import workbook
from .entities import ENTITIES
from .entities.base import CellError, Column, Entity, Plan, RowError
from .models import ImportJob, ImportJobRow, ImportMode, ImportStatus, RowOutcome

logger = logging.getLogger(__name__)

RUN = "imports.job.run"
BATCH = 500


def entity_for(key: str) -> Entity:
    found = ENTITIES.get(key)
    if found is None:
        raise ValidationFailed(
            "Unknown kind of data.", message_bn="অজানা ধরনের তথ্য।",
            details=[{"field": "entity", "code": "invalid_choice", "message": "Unknown kind of data."}],
        )  # fmt: skip
    return found


def guard(actor: User, organization: Organization, entity: Entity, *, export: bool = False) -> None:
    """Imports and exports need `imports.job.run` plus what the screens need for the same data, organization-wide."""
    needed = (RUN, entity.export_permission) if export else (RUN, *entity.import_permissions)
    for code in needed:
        if not rbac_selectors.effective_scope(actor, organization, code).everything:
            raise PermissionDeniedError(
                "Imports and exports of master data need an organization-wide role that also allows changing it.",
                message_bn="মাস্টার ডেটার ইম্পোর্ট ও এক্সপোর্টের জন্য প্রতিষ্ঠানব্যাপী ভূমিকা প্রয়োজন।",
                code="scope_too_narrow",
            )


def _own(job: ImportJob, organization: Organization) -> None:
    if job.organization_id != organization.pk:
        raise NotFoundError()


# ---------------------------------------------------------------- upload
@transaction.atomic
def create_job(
    actor: User, organization: Organization, entity_key: str, mode: str, file_name: str, content: bytes
) -> ImportJob:
    entity = entity_for(entity_key)
    guard(actor, organization, entity)
    if mode not in ImportMode.values:
        raise ValidationFailed(
            "Unknown import mode.", message_bn="অজানা ইম্পোর্ট পদ্ধতি।",
            details=[{"field": "mode", "code": "invalid_choice", "message": "Unknown import mode."}],
        )  # fmt: skip
    columns = entity.columns(organization)
    keys, unknown, rows = workbook.read_rows(content, file_name, columns)
    digest = hashlib.sha256(content).hexdigest()
    warnings: list[dict[str, Any]] = []
    earlier = (
        ImportJob.objects.for_org(organization)
        .filter(entity=entity.key, file_hash=digest, status=ImportStatus.COMPLETED)
        .order_by("-committed_at")
        .first()
    )
    if earlier is not None and not entity.batch:  # a batch file adds again: the commit refuses it instead
        warnings.append({
            "code": "already_imported", "job": str(earlier.pk),
            "at": earlier.committed_at.isoformat() if earlier.committed_at else "",
            "message_en": "This exact file was already imported. Importing it again changes nothing that is unchanged.",
            "message_bn": "এই ফাইলটি আগেই ইম্পোর্ট করা হয়েছে। আবার ইম্পোর্ট করলে অপরিবর্তিত কিছু বদলাবে না।",
        })  # fmt: skip
    if unknown:
        warnings.append({
            "code": "unknown_columns", "columns": unknown,
            "message_en": f"These columns are not known and were ignored: {', '.join(unknown)}.",
            "message_bn": f"এই কলামগুলো চেনা যায়নি, তাই বাদ দেওয়া হয়েছে: {', '.join(unknown)}।",
        })  # fmt: skip
    job = ImportJob.objects.create(
        organization=organization, entity=entity.key, mode=mode, file_name=file_name[:255], file_hash=digest,
        columns=keys, row_count=len(rows), warnings=warnings, created_by=actor, updated_by=actor,
    )  # fmt: skip
    ImportJobRow.objects.bulk_create(
        [ImportJobRow(job=job, row_number=number, data=data) for number, data in rows], batch_size=BATCH
    )
    summary = {"entity": job.entity, "mode": job.mode, "file_name": job.file_name, "rows": job.row_count}
    audit.record(actor, "imports.job.uploaded", job, audit.diff({}, summary))
    return job


# ---------------------------------------------------------------- one run over the rows
@dataclass
class Totals:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: int = 0


def _problems_of(error: Exception, columns: list[Column]) -> list[dict[str, str]]:
    """The cell problems carried by a failure, as {column, code, message_en, message_bn}."""
    known = {c.key for c in columns}

    def column_of(field: str | None) -> str:
        if not field:
            return ""
        if field.startswith("lines["):  # a refusal of a document that a row is one line of
            field = field.rsplit(".", 1)[-1]
            field = "sku" if field == "item" else field
        if field.startswith("custom_fields."):
            return "cf." + field.split(".", 1)[1]
        return (
            {"parent": "path", "sku": "sku"}.get(field, field) if field in known or field in ("parent", "sku") else ""
        )

    if isinstance(error, RowError):
        return [{"column": p.column, "code": p.code, "message_en": p.en, "message_bn": p.bn} for p in error.problems]
    if isinstance(error, CellError):
        return [{"column": error.column, "code": error.code, "message_en": error.en, "message_bn": error.bn}]
    if isinstance(error, ApiError):
        details = [d for d in error.details if isinstance(d, dict)]
        if details:
            return [
                {
                    "column": column_of(str(d.get("field") or "")), "code": str(d.get("code") or error.code),
                    "message_en": str(d.get("message") or error.message),
                    "message_bn": str(
                        d.get("message_bn") or (error.message_bn if len(details) == 1 else d.get("message") or "")
                    ),
                }
                for d in details
            ]  # fmt: skip
        return [
            {
                "column": "",
                "code": error.code,
                "message_en": error.message,
                "message_bn": error.message_bn or error.message,
            }
        ]
    if isinstance(error, DataError):  # a value too long or too large for its column: only that row fails
        return [
            {
                "column": "",
                "code": "value_too_large",
                "message_en": "A value on this row is too long or too large for its column.",
                "message_bn": "এই সারির একটি মান ঘরের জন্য বেশি দীর্ঘ বা বড়।",
            }
        ]
    if isinstance(error, IntegrityError | DjangoValidationError):
        return [
            {
                "column": "",
                "code": "database_error",
                "message_en": "The database refused this row.",
                "message_bn": "ডেটাবেস সারিটি গ্রহণ করেনি।",
            }
        ]
    raise error


# FUTURE(14.4): batch-aware master data services (cached reference lookups, bulk SKU numbers) to bring 10,000 items
# under two minutes without a second write path (D-048 (10)).
def _run_rows(job: ImportJob, actor: User, rows: list[ImportJobRow], *, dry_run: bool) -> Totals:
    entity = entity_for(job.entity)
    organization = job.organization
    columns = entity.columns(organization)
    ctx = entity.begin(organization)
    entity.prepare(ctx, [r.data for r in rows])
    seen: dict[tuple[str, ...], int] = {}
    totals = Totals()
    for index in entity.order([r.data for r in rows]):
        row = rows[index]
        ctx.extra["row_number"] = row.row_number
        row.errors, row.record_id = [], None
        try:
            with transaction.atomic():  # a savepoint: a failed row leaves nothing behind
                plan: Plan = entity.plan(ctx, row.data, columns)
                if plan.key[0] != "":
                    first = seen.setdefault(plan.key, row.row_number)
                    if first != row.row_number:
                        raise CellError(
                            "", "duplicate_in_file", f"The same record appears on row {first} of this file.",
                            f"একই রেকর্ড এই ফাইলের {first} নম্বর সারিতেও আছে।",
                        )  # fmt: skip
                obj = plan.existing
                if plan.action == "CREATE":
                    obj = entity.create(ctx, actor, plan.values)
                    entity.after_create(ctx, obj, plan.values)
                elif plan.action == "UPDATE":
                    obj = entity.change(ctx, actor, plan.existing, plan.values, plan.changed)
                row.outcome = RowOutcome(plan.action)
                row.record_id = getattr(obj, "pk", None)
        except (RowError, CellError, ApiError, IntegrityError, DataError, DjangoValidationError) as error:
            row.outcome, row.errors = RowOutcome.ERROR, _problems_of(error, columns)
            row.record_id = None
    if entity.batch:
        by_number = {row.row_number: row for row in rows}
        for numbers, record_id, refusal in entity.finish(ctx, actor, job.pk):
            for number in numbers:
                row = by_number[number]
                row.record_id = record_id
                if refusal is not None:
                    row.outcome, row.errors = RowOutcome.ERROR, _problems_of(refusal, columns)
    for row in rows:
        totals.created += row.outcome == RowOutcome.CREATE
        totals.updated += row.outcome == RowOutcome.UPDATE
        totals.unchanged += row.outcome == RowOutcome.UNCHANGED
        totals.errors += row.outcome == RowOutcome.ERROR
    return totals


def _save_rows(rows: list[ImportJobRow]) -> None:
    ImportJobRow.objects.bulk_update(rows, ["outcome", "errors", "record_id", "updated_at"], batch_size=BATCH)


def _rows_of(job: ImportJob) -> list[ImportJobRow]:
    return list(ImportJobRow.objects.filter(job=job).order_by("row_number"))


def _set_counts(job: ImportJob, totals: Totals) -> None:
    job.created_count, job.updated_count = totals.created, totals.updated
    job.unchanged_count, job.error_count = totals.unchanged, totals.errors


def _fail(job: ImportJob, reason: str) -> None:
    job.status, job.failure = ImportStatus.FAILED, reason[:2000]
    job.save(update_fields=["status", "failure"])


# ---------------------------------------------------------------- dry run
def run_validation(job_id: Any, actor_id: Any) -> ImportJob:
    """The dry run. Safe to repeat. Writes only the job's own bookkeeping."""
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().select_related("organization").get(pk=job_id)
        if job.status not in (ImportStatus.UPLOADED, ImportStatus.VALIDATED, ImportStatus.VALIDATING):
            return job  # already committed, failed or discarded: nothing to check (a repeated delivery)
        job.status = ImportStatus.VALIDATING
        job.save(update_fields=["status"])
    actor = User.objects.get(pk=actor_id)
    rows = _rows_of(job)
    try:
        with transaction.atomic():
            totals = _run_rows(job, actor, rows, dry_run=True)
            transaction.set_rollback(True)  # nothing of the dry run stays
    except Exception as error:
        logger.exception("import dry run failed", extra={"job": str(job.pk)})
        _fail(job, f"{type(error).__name__}: {error}")
        return job
    _save_rows(rows)
    _set_counts(job, totals)
    job.status, job.validated_at, job.failure = ImportStatus.VALIDATED, timezone.now(), ""
    job.save()
    return job


# ---------------------------------------------------------------- commit
def start_commit(actor: User, job: ImportJob) -> ImportJob:
    """Claim the job for a commit (the API calls this, then queues the task)."""
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().get(pk=job.pk)
        guard(actor, job.organization, entity_for(job.entity))
        if job.status != ImportStatus.VALIDATED:
            raise InvalidState(
                "Only a checked file can be imported. Wait for the check to finish.",
                message_bn="শুধু যাচাই করা ফাইল ইম্পোর্ট করা যায়। যাচাই শেষ হওয়া পর্যন্ত অপেক্ষা করুন।",
            )
        if job.mode == ImportMode.ALL_OR_NOTHING and job.error_count:
            raise UnprocessableError(
                "This file has errors. Fix them, or import row by row to skip the rows with errors.",
                message_bn="ফাইলে ভুল আছে। ঠিক করুন, অথবা ভুল সারি বাদ দিতে সারি-ভিত্তিক ইম্পোর্ট বেছে নিন।",
                code="has_errors",
            )
        if job.error_count == job.row_count:
            raise UnprocessableError(
                "Every row has an error, so there is nothing to import.",
                message_bn="প্রতিটি সারিতে ভুল, তাই ইম্পোর্ট করার কিছু নেই।", code="nothing_to_import",
            )  # fmt: skip
        entity = entity_for(job.entity)
        if entity.batch:
            earlier = ImportJob.objects.for_org(job.organization).filter(
                entity=job.entity, file_hash=job.file_hash, status=ImportStatus.COMPLETED
            )
            records = ImportJobRow.objects.filter(job__in=earlier, record_id__isnull=False)
            made = records.values_list("record_id", flat=True)
            entity.check_commit(job.organization, {pk for pk in made if pk is not None})
        job.status, job.updated_by = ImportStatus.COMMITTING, actor
        job.save(update_fields=["status", "updated_by"])
    return job


def run_commit(job_id: Any, actor_id: Any) -> ImportJob:
    """The real run. In ALL_OR_NOTHING a single error undoes everything; in PER_ROW each row stands alone.

    The run claims the job first (`started_at`, under a row lock). A second delivery of the task, after a worker
    restart, finds the claim and never writes again: it marks the job FAILED as interrupted, because rows without a
    SKU would otherwise be created twice."""
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().select_related("organization").get(pk=job_id)
        if job.status != ImportStatus.COMMITTING:
            return job  # a repeated delivery of a task that already finished
        if job.started_at is not None:
            _fail(
                job,
                "The import was interrupted (the worker restarted). Some rows may already be imported: export the "
                "data, compare, and upload only what is missing.",
            )
            return job
        job.started_at = timezone.now()
        job.save(update_fields=["started_at"])
    actor = User.objects.get(pk=actor_id)
    rows = _rows_of(job)
    try:
        if job.mode == ImportMode.ALL_OR_NOTHING:
            with transaction.atomic():
                totals = _run_rows(job, actor, rows, dry_run=False)
                if totals.errors:
                    transaction.set_rollback(True)
        else:
            totals = _run_rows(job, actor, rows, dry_run=False)
    except Exception as error:
        logger.exception("import commit failed", extra={"job": str(job.pk)})
        _fail(job, f"{type(error).__name__}: {error}")
        return job
    _save_rows(rows)
    _set_counts(job, totals)
    if job.mode == ImportMode.ALL_OR_NOTHING and totals.errors:
        job.status = ImportStatus.FAILED
        job.failure = "Nothing was imported: the data changed since the check and some rows no longer fit."
    else:
        job.status, job.committed_at, job.failure = ImportStatus.COMPLETED, timezone.now(), ""
    job.save()
    audit.record(actor, "imports.job.committed", job,
                 audit.diff({}, {"status": job.status, "created": job.created_count, "updated": job.updated_count,
                                 "unchanged": job.unchanged_count, "errors": job.error_count}),
                 organization=job.organization)  # fmt: skip
    return job


@transaction.atomic
def discard(actor: User, job: ImportJob) -> ImportJob:
    job = ImportJob.objects.select_for_update().get(pk=job.pk)
    guard(actor, job.organization, entity_for(job.entity))
    if job.status not in (ImportStatus.UPLOADED, ImportStatus.VALIDATED, ImportStatus.FAILED):
        raise InvalidState("This import can no longer be discarded.", message_bn="এই ইম্পোর্ট আর বাতিল করা যাবে না।")
    job.status, job.updated_by = ImportStatus.DISCARDED, actor
    job.save(update_fields=["status", "updated_by"])
    audit.record(actor, "imports.job.discarded", job, None)
    return job


# ---------------------------------------------------------------- files
def template_file(actor: User, organization: Organization, entity_key: str) -> bytes:
    entity = entity_for(entity_key)
    guard(actor, organization, entity, export=True)  # a template only shows the columns: the view permission
    return workbook.build_template(
        entity.columns(organization), entity.lists(organization), entity.label_en, entity.label_bn
    )


def export_file(actor: User, organization: Organization, entity_key: str) -> bytes:
    entity = entity_for(entity_key)
    guard(actor, organization, entity, export=True)
    if not entity.can_export:
        raise NotFoundError()
    return workbook.build_export(entity.columns(organization), entity.export_rows(organization))


def error_file(actor: User, job: ImportJob) -> bytes:
    entity = entity_for(job.entity)
    guard(actor, job.organization, entity)
    failed = [
        (r.row_number, r.data, r.errors)
        for r in ImportJobRow.objects.filter(job=job, outcome=RowOutcome.ERROR).order_by("row_number")
    ]
    return workbook.build_error_file(entity.columns(job.organization), failed)
