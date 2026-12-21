"""Saved dashboard layouts (8.1). The dashboards and their widgets are registered in code (`widgets.py`, D-073)."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel


class SavedDashboardLayout(BaseModel, OrgOwnedModel):
    """Of one person (`user`) or the default of one role (`role`), never both."""

    dashboard = models.CharField(max_length=40)
    user = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    role = models.ForeignKey("rbac.Role", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    layout = models.JSONField(default=list)  # [{code, x, y, w, h, hidden}]
    filters = models.JSONField(default=dict)  # {days, warehouses, category}

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(user__isnull=False, role__isnull=True) | Q(user__isnull=True, role__isnull=False),
                name="analytics_layout_user_or_role",
            ),
            models.UniqueConstraint(
                fields=["organization", "dashboard", "user"],
                condition=Q(user__isnull=False),
                name="analytics_layout_one_per_user",
            ),
            models.UniqueConstraint(
                fields=["organization", "dashboard", "role"],
                condition=Q(role__isnull=False),
                name="analytics_layout_one_per_role",
            ),
        ]


class ReportAction(models.TextChoices):
    VIEW = "view", "View"
    EXPORT_PDF = "export_pdf", "Export PDF"
    EXPORT_XLSX = "export_xlsx", "Export Excel"
    EXPORT_CSV = "export_csv", "Export CSV"


class ExportFormat(models.TextChoices):
    PDF = "pdf", "PDF"
    XLSX = "xlsx", "Excel"
    CSV = "csv", "CSV"


class ExecutionStatus(models.TextChoices):
    QUEUED = "QUEUED", "Queued"
    RUNNING = "RUNNING", "Running"
    DONE = "DONE", "Done"
    FAILED = "FAILED", "Failed"


class ReportRoleAccess(BaseModel, OrgOwnedModel):
    """What one role may do with one report. Without a row, the report's own default for the role code applies."""

    role = models.ForeignKey("rbac.Role", on_delete=models.CASCADE, related_name="+")
    report_code = models.CharField(max_length=60)
    can_view = models.BooleanField(default=False)
    can_export_pdf = models.BooleanField(default=False)
    can_export_xlsx = models.BooleanField(default=False)
    can_export_csv = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "role", "report_code"], name="analytics_report_access_once"
            ),
            models.CheckConstraint(
                condition=Q(can_view=True) | Q(can_export_pdf=False, can_export_xlsx=False, can_export_csv=False),
                name="analytics_report_export_needs_view",
            ),
        ]


class SavedReport(BaseModel, OrgOwnedModel):
    """A person's own choice of filters, columns and mode, under a name."""

    # FUTURE(13.4): report subscriptions send a saved report on a schedule.

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    report_code = models.CharField(max_length=60)
    name = models.CharField(max_length=120)
    params = models.JSONField(default=dict)  # {columns, mode, filters}

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user", "report_code", "name"], name="analytics_saved_report_name"
            )
        ]


class ReportExecution(BaseModel, OrgOwnedModel):
    """One export: who asked for what, over which warehouses, and the file when it was made in the background."""

    user = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    report_code = models.CharField(max_length=60)
    format = models.CharField(max_length=4, choices=ExportFormat.choices)
    language = models.CharField(max_length=2, default="en")
    params = models.JSONField(default=dict)  # {columns, mode, filters}
    warehouse_ids = models.JSONField(default=list)  # what was in reach and asked for
    status = models.CharField(max_length=8, choices=ExecutionStatus.choices)
    row_count = models.PositiveIntegerField(default=0)
    file = models.CharField(max_length=300, blank=True, default="")  # storage key; never shown to clients
    file_name = models.CharField(max_length=200, blank=True, default="")
    failure = models.CharField(max_length=300, blank=True, default="")
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["organization", "user", "-created_at"], name="analytics_execution_mine")]


class MonthlySnapshot(BaseModel, OrgOwnedModel):
    """The stock of one finished month, taken once (8.6, B17). Neither it nor its lines are ever changed or deleted:
    a trigger in the database sees to that too."""

    period_start = models.DateField()  # the first of the month
    period_end = models.DateField()
    taken_at = models.DateTimeField()

    class Meta:
        ordering = ["-period_start"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "period_start"], name="analytics_snapshot_once"),
        ]


class SnapshotLine(BaseModel, OrgOwnedModel):
    """One item and lot in one warehouse over the month. Opening + in - out + revaluation = closing."""

    snapshot = models.ForeignKey(MonthlySnapshot, on_delete=models.PROTECT, related_name="lines")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    opening_qty = models.DecimalField(max_digits=18, decimal_places=6)
    in_qty = models.DecimalField(max_digits=18, decimal_places=6)
    out_qty = models.DecimalField(max_digits=18, decimal_places=6)
    closing_qty = models.DecimalField(max_digits=18, decimal_places=6)
    opening_value = models.DecimalField(max_digits=20, decimal_places=6)
    in_value = models.DecimalField(max_digits=20, decimal_places=6)
    out_value = models.DecimalField(max_digits=20, decimal_places=6)
    revaluation_value = models.DecimalField(max_digits=20, decimal_places=6)
    closing_value = models.DecimalField(max_digits=20, decimal_places=6)
    # reservations have no history: unknown (null) for a month snapshotted later than its turn
    reserved_qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["snapshot", "warehouse", "item", "lot"],
                name="analytics_snapshot_line_once",
                nulls_distinct=False,
            ),
        ]
        indexes = [models.Index(fields=["organization", "snapshot", "warehouse"], name="analytics_snapshot_line_wh")]


class SnapshotPlace(BaseModel, OrgOwnedModel):
    """Where the closing quantity of a line lay."""

    line = models.ForeignKey(SnapshotLine, on_delete=models.PROTECT, related_name="places")
    location = models.ForeignKey("warehouses.Location", on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=18, decimal_places=6)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["line", "location"], name="analytics_snapshot_place_once")]
