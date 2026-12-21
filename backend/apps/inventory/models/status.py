"""Inventory statuses and adjustment reasons: the two small lists an organization can extend (5.1).

A status says what condition a stock balance is in. `counts_as_stock` decides whether it is part of what the
organization owns (a LOST or DISPOSED balance is not), `available_for_issue` whether it can be issued or reserved.
The system statuses exist in every organization and keep their code; an organization may add more.
"""

from __future__ import annotations

from typing import Any

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class StatusCode(models.TextChoices):
    AVAILABLE = "AVAILABLE", "Available"
    IN_TRANSIT = "IN_TRANSIT", "In transit"
    DAMAGED = "DAMAGED", "Damaged"
    QUARANTINED = "QUARANTINED", "Quarantined"
    LOST = "LOST", "Lost"
    EXPIRED = "EXPIRED", "Expired"
    RETURNED = "RETURNED", "Returned"
    DISPOSED = "DISPOSED", "Disposed"
    SCRAP_PENDING = "SCRAP_PENDING", "Scrap pending"
    QUALITY_INSPECTION = "QUALITY_INSPECTION", "Quality inspection"


class StockState(models.TextChoices):
    """The state a status counts in (CR-102). "Reserved" is not listed: it is what reservations hold, taken out of the
    stock of whatever status it is in."""

    UNRESTRICTED = "UNRESTRICTED", "Unrestricted"
    QUALITY_INSPECTION = "QUALITY_INSPECTION", "Quality inspection"
    BLOCKED = "BLOCKED", "Blocked"
    RETURNS = "RETURNS", "Returns"
    IN_TRANSFER = "IN_TRANSFER", "In transfer"


class InventoryStatus(BaseModel, OrgOwnedModel, SoftDeleteModel):
    code = models.CharField(max_length=30)
    name_en = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True, default="")
    counts_as_stock = models.BooleanField(default=True)
    available_for_issue = models.BooleanField(default=False)
    is_system = models.BooleanField(default=False, editable=False)
    # Empty for a status that is not stock. Filled by `save()` when not given.
    stock_state = models.CharField(max_length=20, choices=StockState.choices, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="inventory_status_org_code_uniq"),
            # Stock that is not part of the organization's stock cannot be issued from.
            models.CheckConstraint(
                condition=Q(counts_as_stock=True) | Q(available_for_issue=False),
                name="inventory_status_issuable_counts",
            ),
            # Every status that is stock is in exactly one state, so the states add up to on hand.
            models.CheckConstraint(
                condition=Q(counts_as_stock=True, stock_state__gt="") | Q(counts_as_stock=False, stock_state=""),
                name="inventory_status_state_iff_stock",
            ),
            models.CheckConstraint(
                condition=Q(available_for_issue=False) | Q(stock_state="UNRESTRICTED"),
                name="inventory_status_issuable_unrestricted",
            ),
        ]
        ordering = ["code"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.counts_as_stock:
            self.stock_state = ""
        elif self.available_for_issue:
            self.stock_state = StockState.UNRESTRICTED
        elif self.stock_state in ("", StockState.UNRESTRICTED):
            self.stock_state = StockState.BLOCKED
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.code


class ReasonDirection(models.TextChoices):
    INCREASE = "INCREASE", "Increases stock"
    DECREASE = "DECREASE", "Decreases stock"
    EITHER = "EITHER", "Either"


class AdjustmentReason(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """The configurable list of reason codes an adjustment, a disposal or a write-off must carry (CONCEPT §50).
    A transaction stores the reason's code as text, so history stays readable if the reason is retired."""

    code = models.CharField(max_length=40)
    name_en = models.CharField(max_length=150)
    name_bn = models.CharField(max_length=150, blank=True, default="")
    direction = models.CharField(max_length=10, choices=ReasonDirection.choices, default=ReasonDirection.EITHER)
    is_system = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="inventory_reason_org_code_uniq"),
        ]
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code
