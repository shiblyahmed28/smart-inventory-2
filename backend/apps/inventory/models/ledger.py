"""The ledger proper (5.1): immutable movements and the balances projected from them.

`InventoryMovement` rows are only ever inserted, by `post_transaction()` (5.2). `InventoryBalance` is the running total
per (warehouse, location, item, lot, unit, status, pool, grade); it can always be rebuilt from the movements
(`make ledger-verify`,
5.2) and is protected by CHECK constraints, so a bug in the posting code cannot leave a negative or over-reserved row.
"""

from __future__ import annotations

from typing import Any, NoReturn

from django.conf import settings
from django.contrib.postgres.indexes import BrinIndex
from django.db import models
from django.db.models import F, Q

from core.common.models import BaseModel, OrgOwnedModel, UUIDv7

from .guards import AppendOnlyQuerySet, refuse


class MovementQuerySet(AppendOnlyQuerySet["InventoryMovement"]):
    label = "An inventory movement"


class InventoryMovement(OrgOwnedModel):
    """One signed change of one balance. The database refuses UPDATE and DELETE (trigger `prevent_mutation`)."""

    id = models.UUIDField(primary_key=True, db_default=UUIDv7(), editable=False)
    txn = models.ForeignKey("inventory.InventoryTransaction", on_delete=models.PROTECT, related_name="movements")
    line = models.ForeignKey("inventory.TransactionLine", on_delete=models.PROTECT, related_name="movements")
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey("warehouses.Location", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.ForeignKey("inventory.InventoryStatus", on_delete=models.PROTECT, related_name="+")
    pool = models.ForeignKey("inventory.StockPool", on_delete=models.PROTECT, related_name="+")
    grade = models.ForeignKey("inventory.StockGrade", on_delete=models.PROTECT, related_name="+")
    qty_delta = models.DecimalField(max_digits=18, decimal_places=6)  # signed, in the item's base unit
    value_delta = models.DecimalField(max_digits=20, decimal_places=6, default=0)  # signed money
    # the pool the money belongs to (5.3); NULL only on rows written before valuation existed
    valuation = models.ForeignKey(
        "inventory.ItemValuation", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    unit_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    balance_after = models.DecimalField(max_digits=18, decimal_places=6)  # on hand of the balance after this movement
    posted_at = models.DateTimeField()
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    objects = MovementQuerySet.as_manager()  # type: ignore[misc]

    class Meta:
        ordering = ["posted_at", "id"]
        constraints = [models.CheckConstraint(condition=~Q(qty_delta=0), name="inventory_movement_delta_not_zero")]
        indexes = [
            models.Index(fields=["organization", "item", "warehouse", "posted_at"], name="inv_mov_item_wh_time_idx"),
            BrinIndex(fields=["posted_at"], name="inv_mov_posted_brin"),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            refuse("An inventory movement")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> NoReturn:
        refuse("An inventory movement")


class InventoryBalance(BaseModel, OrgOwnedModel):
    """Stock of one item in one place in one status. Written only by `post_transaction()` (5.2).

    `allow_negative` is copied from the warehouse's setting `inventory.allow_negative_stock` when the posting service
    creates or touches the row; it lets the CHECK constraints below tell a deliberate negative balance from a bug.
    Available = `on_hand` - `reserved`.
    """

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
    on_hand = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    reserved = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    # The sum of its movements' `value_delta`, not the worth of the place: that is on_hand x the pool's average cost,
    # and under an average this sum can be below zero for one place while its pool is not (D-057).
    value = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    allow_negative = models.BooleanField(default=False)
    last_movement_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["warehouse_id", "location_id", "item_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "warehouse", "location", "item", "lot", "unit", "status", "pool", "grade"],
                name="inventory_balance_key_uniq",
                nulls_distinct=False,
            ),
            models.CheckConstraint(condition=Q(reserved__gte=0), name="inventory_balance_reserved_not_negative"),
            models.CheckConstraint(
                condition=Q(on_hand__gte=0) | Q(allow_negative=True), name="inventory_balance_on_hand_not_negative"
            ),
            # Reserved never exceeds on hand. Where negative stock is allowed on_hand can be below zero, and then
            # nothing can be reserved (reserved = 0), which is what "reserved <= max(on_hand, 0)" means.
            models.CheckConstraint(
                condition=Q(reserved__lte=F("on_hand")) | (Q(allow_negative=True) & Q(reserved=0)),
                name="inventory_balance_reserved_within_on_hand",
            ),
            # Never for serialized items: a balance of one identified unit can not be negative.
            models.CheckConstraint(
                condition=Q(unit__isnull=True) | Q(allow_negative=False), name="inventory_balance_unit_not_negative"
            ),
            # a unit is one thing: a balance of it holds 0 or 1, and only one balance can hold it
            models.CheckConstraint(
                condition=Q(unit__isnull=True) | Q(on_hand__gte=0, on_hand__lte=1),
                name="inventory_balance_unit_is_one",
            ),
            models.UniqueConstraint(
                fields=["organization", "unit"],
                condition=Q(unit__isnull=False, on_hand__gt=0),
                name="inventory_balance_unit_one_place",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "warehouse", "item"], name="inv_bal_org_wh_item_idx"),
            models.Index(
                fields=["organization", "warehouse", "item"],
                condition=Q(on_hand__gt=0),
                name="inv_bal_in_stock_idx",
            ),
        ]
