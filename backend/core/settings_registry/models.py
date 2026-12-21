"""Stored configuration: setting values, module flags, terminology overrides and number series.

Definitions are code (registry.py); only values are rows. SYSTEM rows have no organization.
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.crypto import EncryptedTextField
from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel

from .registry import Level


class SettingValue(BaseModel):
    key = models.CharField(max_length=150)
    level = models.CharField(max_length=20, choices=[(level.value, level.value) for level in Level])
    organization = models.ForeignKey(
        "organizations.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    warehouse_id = models.UUIDField(null=True, blank=True)  # a plain id on purpose (D-050)
    # Plain ids (D-050): the registry stays free of app tables, and warehouses and items are never deleted, so no value
    # can point at a missing row. (The warehouse lists of roles and assignments are real FKs: D-051.)
    # TBD: the API that sets warehouse and item overrides (the tables exist since 3.2 and 4.1; no prompt owns it yet).
    item_id = models.UUIDField(null=True, blank=True)
    value = models.JSONField(null=True, blank=True)
    secret_value = EncryptedTextField(null=True, blank=True)  # only for definitions with secret=True

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["key", "level", "organization", "warehouse_id", "item_id"],
                nulls_distinct=False,
                name="uniq_setting_value_per_target",
            ),
            models.CheckConstraint(
                condition=(
                    Q(level="SYSTEM", organization__isnull=True, warehouse_id__isnull=True, item_id__isnull=True)
                    | Q(
                        level="ORGANIZATION",
                        organization__isnull=False,
                        warehouse_id__isnull=True,
                        item_id__isnull=True,
                    )
                    | Q(level="WAREHOUSE", organization__isnull=False, warehouse_id__isnull=False, item_id__isnull=True)
                    | Q(level="ITEM", organization__isnull=False, warehouse_id__isnull=True, item_id__isnull=False)
                ),
                name="setting_value_target_matches_level",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.key} @ {self.level}"


class FeatureFlag(BaseModel):
    """Whether a module is on. A row with an organization wins over the system row (organization NULL)."""

    key = models.CharField(max_length=60)
    organization = models.ForeignKey(
        "organizations.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    enabled = models.BooleanField()
    rollout_note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["key", "organization"], nulls_distinct=False, name="uniq_feature_flag")
        ]

    def __str__(self) -> str:
        return f"{self.key}={self.enabled}"


class TerminologyOverride(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """An organization's own wording for one UI label."""

    key = models.CharField(max_length=200)  # an i18n key of the frontend, e.g. "menu:warehouses"
    text_en = models.CharField(max_length=300, blank=True, default="")
    text_bn = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["key"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="uniq_terminology_key_per_org")]

    def __str__(self) -> str:
        return self.key


class NumberReset(models.TextChoices):
    FISCAL_YEAR = "FISCAL_YEAR", "Every fiscal year"
    MONTH = "MONTH", "Every month"
    NEVER = "NEVER", "Never"


class NumberDigits(models.TextChoices):
    LATIN = "latin", "Latin"
    BANGLA = "bangla", "Bangla"


class NumberSeries(BaseModel, OrgOwnedModel):
    """One counter of a document type: per period (`reset`), and per warehouse when the pattern holds `{WH}`.
    `prefix`, `pattern`, `reset` and `digits` are the same on every row of a document type. Numbers are taken with
    `services.next_number`."""

    doc_type = models.CharField(max_length=60)
    fiscal_year = models.ForeignKey("organizations.FiscalYear", on_delete=models.PROTECT, related_name="+")
    prefix = models.CharField(max_length=20)
    pattern = models.CharField(max_length=100)
    next_value = models.PositiveBigIntegerField(default=1)
    reset = models.CharField(max_length=12, choices=NumberReset.choices, default=NumberReset.FISCAL_YEAR)
    digits = models.CharField(max_length=6, choices=NumberDigits.choices, default=NumberDigits.LATIN)  # display only
    warehouse = models.ForeignKey(
        "warehouses.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    period = models.CharField(max_length=10)  # the fiscal year's code, "YYYY-MM", or "ALL"

    class Meta:
        ordering = ["doc_type", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "doc_type", "period", "warehouse"],
                name="uniq_number_series_period",
                nulls_distinct=False,
            ),
            models.CheckConstraint(condition=Q(next_value__gte=1), name="number_series_next_value_gte_1"),
        ]

    def __str__(self) -> str:
        return f"{self.doc_type} {self.fiscal_year_id}"
