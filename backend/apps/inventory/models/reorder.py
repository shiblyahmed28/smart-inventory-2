"""Reorder events (6.7): one per item and warehouse while the stock is at or below the reorder point."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel


class ReorderState(models.TextChoices):
    OPEN = "OPEN", "Open"
    ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
    RESOLVED = "RESOLVED", "Resolved"


class ReorderEvent(BaseModel, OrgOwnedModel):
    """Raised after a posting, not by hand. FUTURE(10.1): a purchase requisition is written from it."""

    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    available_at_trigger = models.DecimalField(max_digits=18, decimal_places=6)
    reorder_point = models.DecimalField(max_digits=18, decimal_places=6)
    reorder_qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    state = models.CharField(max_length=12, choices=ReorderState.choices, default=ReorderState.OPEN)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by_transaction = models.ForeignKey(
        "inventory.InventoryTransaction", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # an acknowledged one is still unresolved, so it blocks a second one too (D-067)
            models.UniqueConstraint(
                fields=["organization", "item", "warehouse"],
                condition=~Q(state=ReorderState.RESOLVED),
                name="uniq_unresolved_reorder_event",
            )
        ]
        indexes = [models.Index(fields=["organization", "warehouse", "state"], name="reorder_org_wh_state_idx")]
