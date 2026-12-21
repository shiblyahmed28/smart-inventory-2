"""Label templates and the record of what was printed (CONCEPT §32)."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel, VersionedModel


class Layout(models.TextChoices):
    SINGLE = "SINGLE", "One label per page"
    SHEET = "SHEET", "A4 sheet"


class Symbology(models.TextChoices):
    CODE128 = "CODE128", "Code 128"
    QR = "QR", "QR code"
    BOTH = "BOTH", "Code 128 and QR"


class LabelLanguage(models.TextChoices):
    EN = "en", "English"
    BN = "bn", "Bangla"
    BOTH = "both", "English and Bangla"


class PrintFormat(models.TextChoices):
    PDF = "PDF", "PDF"
    ZPL = "ZPL", "ZPL"


class Technology(models.TextChoices):
    """What a policy can be about today. FUTURE(16.x): RFID and Bluetooth, when there is a reader to satisfy them."""

    BARCODE = "BARCODE", "Barcode"
    QR = "QR", "QR code"


class PolicyLevel(models.TextChoices):
    ORGANIZATION = "ORGANIZATION", "Organization"
    WAREHOUSE = "WAREHOUSE", "Warehouse"
    ITEM_TYPE = "ITEM_TYPE", "Item type"
    ITEM = "ITEM", "Item"


class PolicyValue(models.TextChoices):
    DISABLED = "DISABLED", "Disabled"
    OPTIONAL = "OPTIONAL", "Optional"
    REQUIRED = "REQUIRED", "Required"


class IdentificationPolicy(BaseModel, OrgOwnedModel):
    """Whether a line has to be scanned (CONCEPT §35). The most specific level that says something wins."""

    technology = models.CharField(max_length=10, choices=Technology.choices)
    level = models.CharField(max_length=12, choices=PolicyLevel.choices)
    target_id = models.UUIDField(null=True, blank=True)  # the warehouse, item type or item; NULL for the organization
    value = models.CharField(max_length=8, choices=PolicyValue.choices)

    class Meta:
        ordering = ["technology", "level", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "technology", "level", "target_id"],
                nulls_distinct=False,
                name="identification_policy_uniq",
            ),
            models.CheckConstraint(
                condition=Q(level="ORGANIZATION", target_id__isnull=True)
                | (~Q(level="ORGANIZATION") & Q(target_id__isnull=False)),
                name="identification_policy_target",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.technology} {self.level} {self.value}"


class Direction(models.TextChoices):
    IN = "IN", "Mass stock in"
    OUT = "OUT", "Mass stock out"


class SessionState(models.TextChoices):
    OPEN = "OPEN", "Open"
    POSTED = "POSTED", "Posted"
    DISCARDED = "DISCARDED", "Discarded"


class ScanResult(models.TextChoices):
    VALID = "VALID", "Valid"
    ALREADY_ISSUED = "ALREADY_ISSUED", "Already issued"
    NOT_FOUND = "NOT_FOUND", "Not found"
    OUT_OF_SCOPE = "OUT_OF_SCOPE", "Out of scope"


class ScanSession(BaseModel, OrgOwnedModel):
    """Scans collected on a phone before they become one stock document (D-072). It belongs to who started it."""

    number = models.CharField(max_length=40)
    direction = models.CharField(max_length=3, choices=Direction.choices)
    state = models.CharField(max_length=10, choices=SessionState.choices, default=SessionState.OPEN)
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(
        "masterdata.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    counterparty = models.ForeignKey(
        "masterdata.Party", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    expires_at = models.DateTimeField()
    document_id = models.UUIDField(null=True, blank=True)
    document_number = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="identification_session_number_uniq")
        ]

    def __str__(self) -> str:
        return self.number


class ScanLine(BaseModel, OrgOwnedModel):
    """One scan (OUT), or one row to receive (IN): a blank field of an IN row takes the first row's (D-072)."""

    session = models.ForeignKey(ScanSession, on_delete=models.CASCADE, related_name="lines")
    row_no = models.PositiveIntegerField()
    value = models.CharField(max_length=300, blank=True)
    method = models.CharField(max_length=10, default="MANUAL")
    scanned_values = models.JSONField(default=list, blank=True)
    result = models.CharField(max_length=15, choices=ScanResult.choices)
    reason = models.CharField(max_length=30, blank=True)
    note = models.CharField(max_length=60, blank=True)  # the document a unit already left on
    item = models.ForeignKey("masterdata.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    location = models.ForeignKey(
        "warehouses.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    lot_no = models.CharField(max_length=60, blank=True)
    serial_no = models.CharField(max_length=100, blank=True)
    qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    unit_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["row_no"]
        constraints = [
            models.UniqueConstraint(fields=["session", "row_no"], name="identification_scanline_row_uniq"),
            models.UniqueConstraint(
                fields=["session", "unit"], condition=Q(unit__isnull=False), name="identification_scanline_unit_uniq"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.session_id} #{self.row_no}"


class LabelTemplate(BaseModel, OrgOwnedModel, SoftDeleteModel, VersionedModel):
    """`width_mm` x `height_mm` is one label; a SHEET puts `columns` x `rows` of them on A4."""

    code = models.CharField(max_length=30)
    name_en = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True, default="")
    layout = models.CharField(max_length=10, choices=Layout.choices, default=Layout.SINGLE)
    width_mm = models.DecimalField(max_digits=6, decimal_places=2)
    height_mm = models.DecimalField(max_digits=6, decimal_places=2)
    columns = models.PositiveSmallIntegerField(default=1)
    rows = models.PositiveSmallIntegerField(default=1)
    symbology = models.CharField(max_length=10, choices=Symbology.choices, default=Symbology.CODE128)
    language = models.CharField(max_length=4, choices=LabelLanguage.choices, default=LabelLanguage.BOTH)
    fields = models.JSONField(default=list)  # names from `services.templates.FIELDS`, in print order

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="identification_template_code_uniq"),
            models.CheckConstraint(
                condition=Q(width_mm__gt=0) & Q(height_mm__gt=0) & Q(columns__gt=0) & Q(rows__gt=0),
                name="identification_template_size",
            ),
        ]

    def __str__(self) -> str:
        return self.code


class LabelPrintJob(BaseModel, OrgOwnedModel):
    """One print request: who printed what, on which template. Rows are only added."""

    template = models.ForeignKey(LabelTemplate, on_delete=models.PROTECT, related_name="+")
    format = models.CharField(max_length=3, choices=PrintFormat.choices)
    targets = models.JSONField(default=list)  # [{"type", "id", "value"}]
    copies = models.PositiveSmallIntegerField(default=1)
    label_count = models.PositiveIntegerField()

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["organization", "created_by"], name="identification_job_by_idx")]
