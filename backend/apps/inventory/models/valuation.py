"""What the stock is worth (5.3, D-007, D-057). Written only by the posting service through `services/valuation.py`.

`ItemValuation` is one pool: the quantity and value an average or a FIFO queue runs over. Its `qty` and `value` are the
sums of the movements that name it (`ledger_verify`). `CostLayer` is one FIFO receipt and what is left of it;
`CostLayerConsumption` records what each posting took from which layer, so a reversal puts it back.
"""

from __future__ import annotations

from typing import Any, NoReturn

from django.db import models
from django.db.models import F, Q

from core.common.models import BaseModel, OrgOwnedModel, UUIDv7
from core.organizations.models import ValuationMethod

from .guards import AppendOnlyQuerySet, refuse


class ItemValuation(BaseModel, OrgOwnedModel):
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    # NULL: one pool for the whole organization (setting `valuation.average_scope`)
    warehouse = models.ForeignKey(
        "warehouses.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Only under SPECIFIC identification. Plain ids: a pool is internal to valuation.
    lot_id = models.UUIDField(null=True, blank=True)
    unit_id = models.UUIDField(null=True, blank=True)
    method = models.CharField(max_length=20, choices=ValuationMethod.choices)
    qty = models.DecimalField(max_digits=18, decimal_places=6, default=0)  # below zero only with negative stock
    value = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    avg_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)  # the last one known
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["item_id", "warehouse_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "item", "warehouse", "lot_id", "unit_id"],
                name="inventory_valuation_key_uniq",
                nulls_distinct=False,
            ),
            models.CheckConstraint(condition=Q(value__gte=0), name="inventory_valuation_value_not_negative"),
            models.CheckConstraint(condition=Q(qty__gt=0) | Q(value=0), name="inventory_valuation_no_stock_no_value"),
        ]


class CostLayer(BaseModel, OrgOwnedModel):
    valuation = models.ForeignKey(ItemValuation, on_delete=models.PROTECT, related_name="layers")
    source_txn = models.ForeignKey("inventory.InventoryTransaction", on_delete=models.PROTECT, related_name="+")
    received_at = models.DateTimeField()  # the age FIFO orders by; a transfer keeps it
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    value = models.DecimalField(max_digits=20, decimal_places=6)
    remaining_qty = models.DecimalField(max_digits=18, decimal_places=6)
    remaining_value = models.DecimalField(max_digits=20, decimal_places=6)

    class Meta:
        ordering = ["received_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(remaining_qty__gte=0) & Q(remaining_qty__lte=F("qty")), name="inventory_layer_qty_range"
            ),
            models.CheckConstraint(
                condition=Q(remaining_value__gte=0) & Q(remaining_value__lte=F("value")),
                name="inventory_layer_value_range",
            ),
            models.CheckConstraint(
                condition=Q(remaining_qty__gt=0) | Q(remaining_value=0), name="inventory_layer_empty_has_no_value"
            ),
        ]
        indexes = [
            models.Index(
                fields=["valuation", "received_at", "id"],
                condition=Q(remaining_qty__gt=0),
                name="inv_layer_open_idx",
            )
        ]


class ConsumptionQuerySet(AppendOnlyQuerySet["CostLayerConsumption"]):
    label = "A cost layer consumption"


class CostLayerConsumption(OrgOwnedModel):
    """What one posting took from one layer. Append-only, like the movements."""

    id = models.UUIDField(primary_key=True, db_default=UUIDv7(), editable=False)
    txn = models.ForeignKey("inventory.InventoryTransaction", on_delete=models.PROTECT, related_name="+")
    layer = models.ForeignKey(CostLayer, on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    value = models.DecimalField(max_digits=20, decimal_places=6)

    objects = ConsumptionQuerySet.as_manager()  # type: ignore[misc]

    class Meta:
        ordering = ["txn_id", "layer_id"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            refuse("A cost layer consumption")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> NoReturn:
        refuse("A cost layer consumption")
