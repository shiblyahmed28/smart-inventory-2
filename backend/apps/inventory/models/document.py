"""Stock documents (6.2): what a person fills in before stock moves. A DRAFT can be edited and reserves nothing;
posting hands it to the posting service and links the POSTED `InventoryTransaction`, which is the ledger record.
A posted document never changes: it is corrected by reversing its transaction."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, VersionedModel


class DocumentKind(models.TextChoices):
    STOCK_IN = "STOCK_IN", "Stock in"
    STOCK_OUT = "STOCK_OUT", "Stock out"
    RETURN = "RETURN", "Return"
    ADJUSTMENT = "ADJUSTMENT", "Adjustment"
    STATUS_CHANGE = "STATUS_CHANGE", "Status change"
    POOL_MOVE = "POOL_MOVE", "Pool or grade move"


class LineDirection(models.TextChoices):
    IN = "IN", "Into stock"
    OUT = "OUT", "Out of stock"
    MOVE = "MOVE", "Between statuses"


class DocumentState(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    POSTED = "POSTED", "Posted"
    CANCELLED = "CANCELLED", "Cancelled"


class StockDocument(BaseModel, OrgOwnedModel, VersionedModel):
    kind = models.CharField(max_length=20, choices=DocumentKind.choices)
    state = models.CharField(max_length=10, choices=DocumentState.choices, default=DocumentState.DRAFT)
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(
        "masterdata.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # stock in: who delivered
    counterparty = models.ForeignKey(
        "masterdata.Party", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # stock out: the receiver; stock in and return: who handed it in
    reason_code = models.CharField(max_length=40, blank=True, default="")  # an `AdjustmentReason.code`
    reference_no = models.CharField(max_length=80, blank=True, default="")  # challan, invoice or memo number
    purpose = models.CharField(max_length=300, blank=True, default="")
    remarks = models.CharField(max_length=1000, blank=True, default="")
    # The number of the posted transaction. A draft has none: business numbers are gap-free and given at posting.
    number = models.CharField(max_length=40, blank=True, default="")
    transaction = models.OneToOneField(
        "inventory.InventoryTransaction", null=True, blank=True, on_delete=models.PROTECT, related_name="document"
    )

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(state="POSTED") & Q(transaction__isnull=False))
                | (~Q(state="POSTED") & Q(transaction__isnull=True)),
                name="inventory_doc_posted_link",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "kind", "warehouse", "state"], name="inv_doc_kind_wh_state_idx")
        ]

    def __str__(self) -> str:
        return self.number or f"{self.kind} draft {self.pk}"


class IdentificationMethod(models.TextChoices):
    """How a line was entered (CONCEPT §34). It records, it proves nothing."""

    MANUAL = "MANUAL", "Manual"
    SCAN = "SCAN", "Scanner"
    CAMERA = "CAMERA", "Camera"


class IdentifiedLine(models.Model):
    """A mixin: the line that uses it decides how it is named."""

    identification_method = models.CharField(
        max_length=10, choices=IdentificationMethod.choices, default=IdentificationMethod.MANUAL
    )
    scanned_values = models.JSONField(default=list, blank=True)

    class Meta:
        abstract = True


class StockDocumentLine(IdentifiedLine, BaseModel, OrgOwnedModel):  # noqa: DJ008
    """One line as entered. `location` is where stock goes (`direction` IN), comes from (OUT) or stays while its
    status changes (MOVE, to `to_status`). A lot that does not exist yet is named by `lot_no` and created when the
    document is posted."""

    document = models.ForeignKey(StockDocument, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField()
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    uom = models.ForeignKey("masterdata.UOM", on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(
        "warehouses.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.ForeignKey(
        "inventory.InventoryStatus", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_status = models.ForeignKey(
        "inventory.InventoryStatus", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    pool = models.ForeignKey("inventory.StockPool", on_delete=models.PROTECT, related_name="+")
    grade = models.ForeignKey("inventory.StockGrade", on_delete=models.PROTECT, related_name="+")
    to_pool = models.ForeignKey(
        "inventory.StockPool", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_grade = models.ForeignKey(
        "inventory.StockGrade", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    direction = models.CharField(max_length=4, choices=LineDirection.choices, default=LineDirection.IN)
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    lot_no = models.CharField(max_length=60, blank=True, default="")
    mfg_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    serial_no = models.CharField(max_length=100, blank=True, default="")
    unit_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    remarks = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["document_id", "line_no"]
        constraints = [
            models.UniqueConstraint(fields=["document", "line_no"], name="inventory_docline_no_uniq"),
            models.CheckConstraint(condition=Q(qty__gt=0), name="inventory_docline_qty_positive"),
            models.CheckConstraint(
                condition=Q(unit_cost__isnull=True) | Q(unit_cost__gte=0), name="inventory_docline_cost_not_negative"
            ),
        ]
