"""Organizations: the top-level owner of all data (D-002), their org units, cost centres and fiscal years, and the
memberships that connect users to organizations. Masters are deactivated, never deleted (invariant 14)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class ValuationMethod(models.TextChoices):
    WEIGHTED_AVERAGE = "WEIGHTED_AVERAGE", "Weighted average"
    FIFO = "FIFO", "FIFO"
    SPECIFIC = "SPECIFIC", "Specific identification"


class Organization(BaseModel, SoftDeleteModel):
    code = models.CharField(max_length=30, unique=True)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    legal_name = models.CharField(max_length=300, blank=True, default="")
    # Empty, or the id of an image attachment of this organization (2.4).
    logo_path = models.CharField(max_length=300, blank=True, default="")
    brand_color = models.CharField(max_length=7, blank=True, default="")  # `#RRGGBB`, contrast >= 4.5 on white
    default_language = models.CharField(max_length=2, default="en", choices=[("en", "English"), ("bn", "বাংলা")])
    timezone = models.CharField(max_length=64, default="Asia/Dhaka")
    fiscal_year_start_month = models.PositiveSmallIntegerField(default=7)  # July-June (setting, AGENTS.md)
    base_currency = models.CharField(max_length=3, default="BDT")
    # locked after the first posting (D-007): `ledger_lock` and a trigger (inventory.0004)
    valuation_method = models.CharField(
        max_length=20, choices=ValuationMethod.choices, default=ValuationMethod.WEIGHTED_AVERAGE
    )
    industry_profile = models.CharField(max_length=40, default="generic")  # FUTURE(12.x): profile registry

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(fiscal_year_start_month__gte=1, fiscal_year_start_month__lte=12), name="org_fy_month_1_12"
            )
        ]

    def __str__(self) -> str:
        return self.code


class OrgUnitType(models.TextChoices):
    HQ = "HQ", "Head office"
    DIVISION = "DIVISION", "Division"
    DEPARTMENT = "DEPARTMENT", "Department"
    ZONE = "ZONE", "Zone / region"
    WORKSHOP = "WORKSHOP", "Workshop"
    DEPOT = "DEPOT", "Depot"
    OFFICE = "OFFICE", "Office"


class OrgUnit(BaseModel, OrgOwnedModel, SoftDeleteModel):
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    code = models.CharField(max_length=30)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    type = models.CharField(max_length=20, choices=OrgUnitType.choices, default=OrgUnitType.OFFICE)
    head_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_org_unit_code")]

    def __str__(self) -> str:
        return f"{self.code} {self.name_en}"


class CostCentre(BaseModel, OrgOwnedModel, SoftDeleteModel):
    code = models.CharField(max_length=30)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    org_unit = models.ForeignKey(OrgUnit, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_cost_centre_code")]

    def __str__(self) -> str:
        return f"{self.code} {self.name_en}"


class FiscalYear(BaseModel, OrgOwnedModel):
    code = models.CharField(max_length=9)  # "2026-27", or "2026" when the year starts in January
    start_date = models.DateField()
    end_date = models.DateField()
    is_closed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_fiscal_year_code"),
            models.CheckConstraint(condition=Q(start_date__lt=models.F("end_date")), name="fiscal_year_start_lt_end"),
        ]

    def __str__(self) -> str:
        return self.code


class OrganizationMembership(BaseModel):
    """A user belongs to an organization. At most one default membership per user (partial unique index)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships")
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="memberships")
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["organization__code", "user__username"]
        constraints = [
            models.UniqueConstraint(fields=["user", "organization"], name="uniq_membership_user_org"),
            models.UniqueConstraint(fields=["user"], condition=Q(is_default=True), name="uniq_membership_one_default"),
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.organization}"
