"""Reservations and inter-warehouse transfers (6.5).

A reservation holds part of one balance (`InventoryBalance.reserved`), written only by the posting service. A
transfer's quantities are not counters: they are the sum of its events whose ledger transaction is still POSTED, so
a reversal cannot leave them behind."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q

from core.common.models import BaseModel, OrgOwnedModel, VersionedModel

from .document import IdentifiedLine


def _quantity() -> models.DecimalField:
    return models.DecimalField(max_digits=18, decimal_places=6)


class ReservationState(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    CONSUMED = "CONSUMED", "Consumed"
    RELEASED = "RELEASED", "Released"
    EXPIRED = "EXPIRED", "Expired"


class StockReservation(BaseModel, OrgOwnedModel):
    """`qty` and `used` are in the item's base unit; `qty - used` is held while ACTIVE."""

    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey("warehouses.Location", on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.ForeignKey("inventory.InventoryStatus", on_delete=models.PROTECT, related_name="+")
    pool = models.ForeignKey("inventory.StockPool", on_delete=models.PROTECT, related_name="+")
    grade = models.ForeignKey("inventory.StockGrade", on_delete=models.PROTECT, related_name="+")
    qty = _quantity()
    used = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    state = models.CharField(max_length=10, choices=ReservationState.choices, default=ReservationState.ACTIVE)
    source_doc_type = models.CharField(max_length=40, blank=True, default="")  # "" = made by hand
    source_doc_id = models.UUIDField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    remarks = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(qty__gt=0) & Q(used__gte=0) & Q(used__lte=F("qty")), name="inventory_reservation_qty"
            )
        ]
        indexes = [
            models.Index(fields=["source_doc_type", "source_doc_id"], name="inventory_resv_source_idx"),
            models.Index(fields=["expires_at"], condition=Q(state="ACTIVE"), name="inventory_resv_expiry_idx"),
        ]


class TransferState(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    APPROVED = "APPROVED", "Approved"
    DISPATCHED = "DISPATCHED", "Dispatched"
    PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED", "Partially received"
    RECEIVED = "RECEIVED", "Received"
    CLOSED = "CLOSED", "Closed with a discrepancy resolved"
    CANCELLED = "CANCELLED", "Cancelled"


class StockTransfer(BaseModel, OrgOwnedModel, VersionedModel):
    number = models.CharField(max_length=60)
    state = models.CharField(max_length=20, choices=TransferState.choices, default=TransferState.DRAFT)
    source_warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    destination_warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    reference_no = models.CharField(max_length=80, blank=True, default="")
    remarks = models.CharField(max_length=1000, blank=True, default="")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="inventory_transfer_number_unique"),
            models.CheckConstraint(
                condition=~Q(source_warehouse=F("destination_warehouse")),
                name="inventory_transfer_two_warehouses",
            ),
        ]


class StockTransferLine(IdentifiedLine, BaseModel, OrgOwnedModel):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField()
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    qty = _quantity()  # as entered, in `uom`
    uom = models.ForeignKey("masterdata.UOM", on_delete=models.PROTECT, related_name="+")
    base_qty = _quantity()
    from_location = models.ForeignKey("warehouses.Location", on_delete=models.PROTECT, related_name="+")
    pool = models.ForeignKey("inventory.StockPool", on_delete=models.PROTECT, related_name="+")
    grade = models.ForeignKey("inventory.StockGrade", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reservation = models.ForeignKey(StockReservation, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    remarks = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["transfer", "line_no"], name="inventory_transferline_no_unique"),
            models.CheckConstraint(condition=Q(qty__gt=0) & Q(base_qty__gt=0), name="inventory_transferline_qty"),
        ]


class TransferEventKind(models.TextChoices):
    DISPATCH = "DISPATCH", "Dispatched"
    RECEIVE = "RECEIVE", "Received"
    RETURN = "RETURN", "Returned to the source"
    WRITE_OFF = "WRITE_OFF", "Written off as lost"


class StockTransferEvent(BaseModel, OrgOwnedModel):
    """One line of the transfer's history: what one posting did to one line, in the base unit."""

    transfer = models.ForeignKey(StockTransfer, on_delete=models.PROTECT, related_name="events")
    line = models.ForeignKey(StockTransferLine, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=10, choices=TransferEventKind.choices)
    qty = _quantity()
    transaction = models.ForeignKey("inventory.InventoryTransaction", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0), name="inventory_transferevent_qty")]
