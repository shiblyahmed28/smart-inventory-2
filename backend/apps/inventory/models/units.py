"""Lots, serialized units and the identifiers that find them (5.4, D-016, B15).

A unit's `current_warehouse` / `current_location` are the **official** place and are written only by
`post_transaction()`; `current_location` is NULL while the unit is out of stock, and `current_warehouse` then says which
warehouse it left. The `last_detected_*` fields belong to hardware (16.x): posting never touches them."""

from __future__ import annotations

from django.db import models
from django.db.models import F, Q

from core.common.models import BaseModel, OrgOwnedModel


class IdentifierTarget(models.TextChoices):
    ITEM = "ITEM", "Item"
    LOT = "LOT", "Lot"
    UNIT = "UNIT", "Unit"
    LOCATION = "LOCATION", "Location"


class IdentifierTechnology(models.TextChoices):
    BARCODE = "BARCODE", "Barcode"
    QR = "QR", "QR code"
    RFID = "RFID", "RFID"
    BLUETOOTH = "BLUETOOTH", "Bluetooth"
    OTHER = "OTHER", "Other"


class InventoryLot(BaseModel, OrgOwnedModel):
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    lot_no = models.CharField(max_length=60)
    mfg_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    supplier = models.ForeignKey(
        "masterdata.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    received_txn = models.ForeignKey(
        "inventory.InventoryTransaction", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    attributes = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["item_id", "lot_no"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "item", "lot_no"], name="inventory_lot_no_uniq"),
            models.CheckConstraint(
                condition=Q(mfg_date__isnull=True) | Q(expiry_date__isnull=True) | Q(expiry_date__gte=F("mfg_date")),
                name="inventory_lot_dates_in_order",
            ),
        ]


class InventoryUnit(BaseModel, OrgOwnedModel):
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(InventoryLot, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    oid = models.CharField(max_length=60)
    serial_no = models.CharField(max_length=100, blank=True)
    parent_unit = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    status = models.ForeignKey("inventory.InventoryStatus", on_delete=models.PROTECT, related_name="+")
    current_warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    current_location = models.ForeignKey(
        "warehouses.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # FUTURE(16.x): written by the hardware event layer only, never by posting.
    last_detected_location = models.ForeignKey(
        "warehouses.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    last_detected_at = models.DateTimeField(null=True, blank=True)
    last_detection_source = models.CharField(max_length=60, blank=True)
    detection_confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    custodian_party = models.ForeignKey(
        "masterdata.Party", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    acquired_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["oid"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "oid"], name="inventory_unit_oid_uniq"),
            models.UniqueConstraint(
                fields=["organization", "item", "serial_no"],
                condition=~Q(serial_no=""),
                name="inventory_unit_serial_uniq",
            ),
            models.CheckConstraint(condition=~Q(parent_unit=F("id")), name="inventory_unit_not_own_parent"),
        ]
        indexes = [models.Index(fields=["organization", "current_warehouse", "item"], name="inv_unit_org_wh_item_idx")]


class InventoryIdentifier(BaseModel, OrgOwnedModel):
    """One way to recognise an item, lot, unit or location. Barcode, QR, RFID and Bluetooth all live here; no other
    table has a column per technology (CONCEPT §30)."""

    target_type = models.CharField(max_length=10, choices=IdentifierTarget.choices)
    target_id = models.UUIDField()
    technology = models.CharField(max_length=10, choices=IdentifierTechnology.choices)
    value = models.CharField(max_length=200)
    symbology = models.CharField(max_length=30, blank=True)
    is_primary = models.BooleanField(default=False)
    is_internal = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["target_type", "target_id", "technology", "value"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "technology", "value"],
                condition=Q(is_active=True),
                name="inventory_identifier_active_uniq",
            ),
            models.UniqueConstraint(
                fields=["organization", "target_type", "target_id"],
                condition=Q(is_active=True, is_primary=True),
                name="inventory_identifier_one_primary",
            ),
        ]
        indexes = [models.Index(fields=["organization", "target_type", "target_id"], name="inv_identifier_target_idx")]
