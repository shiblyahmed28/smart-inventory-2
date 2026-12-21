"""Stock pool and grade (CR-101): two configurable dimensions of a stock line.

A pool is what stock is held for (imprest, petty, relief train); a grade is its condition (new, second-hand,
unserviceable). Every organization has one default of each, so one that uses neither sees no change.
`StockGrade.value_factor` is stored only: valuation ignores it (CR-101 choice a).
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class Dimension(BaseModel, OrgOwnedModel, SoftDeleteModel):
    code = models.CharField(max_length=30)
    name_en = models.CharField(max_length=100)
    name_bn = models.CharField(max_length=100, blank=True, default="")
    sort = models.PositiveIntegerField(default=0)
    is_default = models.BooleanField(default=False, editable=False)

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return self.code


class StockPool(Dimension):
    color = models.CharField(max_length=7, blank=True, default="")

    class Meta:
        ordering = ["sort", "code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="inventory_pool_org_code_uniq"),
            models.UniqueConstraint(
                fields=["organization"], condition=Q(is_default=True), name="inventory_pool_one_default"
            ),
            # the default is what a line without a pool gets, so it cannot be retired
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(is_active=True), name="inventory_pool_default_active"
            ),
        ]


class StockGrade(Dimension):
    value_factor = models.DecimalField(max_digits=9, decimal_places=6, default=1)

    class Meta:
        ordering = ["sort", "code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="inventory_grade_org_code_uniq"),
            models.UniqueConstraint(
                fields=["organization"], condition=Q(is_default=True), name="inventory_grade_one_default"
            ),
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(is_active=True), name="inventory_grade_default_active"
            ),
            models.CheckConstraint(condition=Q(value_factor__gte=0), name="inventory_grade_factor_not_negative"),
        ]


class ItemPool(BaseModel, OrgOwnedModel):
    """The pools an item may be held in. No row for an item: every pool is allowed."""

    item = models.ForeignKey("masterdata.Item", on_delete=models.CASCADE, related_name="+")
    pool = models.ForeignKey(StockPool, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "pool"], name="inventory_itempool_uniq")]
