"""Import jobs (3.5). A job is one uploaded file for one kind of master data. The rows of the file are kept in the
database, so checking and committing never depend on a file still being on disk, and the history shows what was sent."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel


class ImportEntity(models.TextChoices):
    UOM = "UOM", "Units of measure"
    CONVERSION = "CONVERSION", "Unit conversions"
    CATEGORY = "CATEGORY", "Categories"
    ITEM_TYPE = "ITEM_TYPE", "Item types"
    BRAND = "BRAND", "Brands"
    MANUFACTURER = "MANUFACTURER", "Manufacturers"
    ITEM = "ITEM", "Items"
    SUPPLIER = "SUPPLIER", "Suppliers"
    PARTY = "PARTY", "Receivers and customers"
    WAREHOUSE = "WAREHOUSE", "Warehouses"
    LOCATION = "LOCATION", "Locations"
    OPENING_STOCK = "OPENING_STOCK", "Opening stock"
    # FUTURE(13.1): external sync (integration clients) reuses ImportJob / ImportJobRow for its inbound batches.


class ImportMode(models.TextChoices):
    ALL_OR_NOTHING = "ALL_OR_NOTHING", "All or nothing"
    PER_ROW = "PER_ROW", "Row by row"


class ImportStatus(models.TextChoices):
    UPLOADED = "UPLOADED", "Uploaded"
    VALIDATING = "VALIDATING", "Checking"
    VALIDATED = "VALIDATED", "Checked"  # the dry run is done; nothing has been written
    COMMITTING = "COMMITTING", "Importing"
    COMPLETED = "COMPLETED", "Imported"
    FAILED = "FAILED", "Failed"
    DISCARDED = "DISCARDED", "Discarded"


class RowOutcome(models.TextChoices):
    PENDING = "PENDING", "Not checked yet"
    CREATE = "CREATE", "New"
    UPDATE = "UPDATE", "Changed"
    UNCHANGED = "UNCHANGED", "Unchanged"
    ERROR = "ERROR", "Error"


class ImportJob(BaseModel, OrgOwnedModel):
    entity = models.CharField(max_length=20, choices=ImportEntity.choices)
    mode = models.CharField(max_length=20, choices=ImportMode.choices, default=ImportMode.ALL_OR_NOTHING)
    status = models.CharField(max_length=12, choices=ImportStatus.choices, default=ImportStatus.UPLOADED)
    file_name = models.CharField(max_length=255)
    file_hash = models.CharField(max_length=64)  # SHA-256 of the uploaded bytes
    columns = models.JSONField(default=list)  # the column keys found in the file's header, in order
    row_count = models.PositiveIntegerField(default=0)
    created_count = models.PositiveIntegerField(default=0)  # rows that make (or, after the commit, made) a new record
    updated_count = models.PositiveIntegerField(default=0)
    unchanged_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    warnings = models.JSONField(default=list)  # [{code, message_en, message_bn, ...}] e.g. already_imported
    failure = models.TextField(blank=True, default="")  # why the job as a whole failed
    validated_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)  # set once when a commit begins: it never begins twice
    committed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "entity", "file_hash"], name="importjob_org_hash_idx")]


class ImportJobRow(BaseModel):
    """One data row of the file. Reached only through its job, which is organization-owned, so it has no
    organization_id of its own (D-048). `data` holds the cells as text, keyed by column key. `outcome` is what the dry
    run predicted, and after the commit what was done."""

    job = models.ForeignKey(ImportJob, on_delete=models.CASCADE, related_name="rows")
    row_number = models.PositiveIntegerField()  # the row in the sheet (the header is row 1)
    data = models.JSONField(default=dict)
    outcome = models.CharField(max_length=10, choices=RowOutcome.choices, default=RowOutcome.PENDING)
    errors = models.JSONField(default=list)  # [{column, code, message_en, message_bn}]
    record_id = models.UUIDField(null=True, blank=True)  # the record made or changed, after a commit

    class Meta:
        ordering = ["row_number"]
        constraints = [
            models.UniqueConstraint(fields=["job", "row_number"], name="uniq_import_row_number"),
            models.CheckConstraint(condition=Q(outcome="ERROR") | Q(errors=[]), name="import_row_errors_only_on_error"),
        ]
