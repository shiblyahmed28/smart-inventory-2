"""RBAC tables (docs/DATABASE.md, D-008). Permissions are global and code-defined; roles and assignments belong to
one organization."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel


class Permission(BaseModel):
    """One row per registered code (`sync_permissions`). Never deleted: a code removed from the code is deactivated."""

    code = models.CharField(max_length=100, unique=True)
    module = models.CharField(max_length=50)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    alias = models.CharField(max_length=60, blank=True, default="")
    is_sensitive = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class ScopeType(models.TextChoices):
    NONE = "NONE", "None"
    ORGANIZATION = "ORGANIZATION", "Whole organization"
    ORG_UNIT = "ORG_UNIT", "Organization unit"
    WAREHOUSES = "WAREHOUSES", "Warehouses"


class ScopeMode(models.TextChoices):
    INHERIT = "INHERIT", "Inherit from role"
    ORGANIZATION = "ORGANIZATION", "Whole organization"
    ORG_UNIT = "ORG_UNIT", "Organization unit"
    WAREHOUSES = "WAREHOUSES", "Warehouses"


class Role(BaseModel, OrgOwnedModel):
    """An editable bundle of permissions with a default scope. Seeded copies of the standard roles are `is_system`."""

    code = models.CharField(max_length=50)
    name_en = models.CharField(max_length=150)
    name_bn = models.CharField(max_length=150, blank=True, default="")
    description = models.TextField(blank=True, default="")
    is_system = models.BooleanField(default=False)  # a seeded standard role; still editable, never deletable
    is_customized = models.BooleanField(default=False)  # permissions edited by an admin: the seeder no longer tops up
    is_active = models.BooleanField(default=True)
    # ORG_UNIT without a default unit: the unit is chosen per assignment (e.g. Requisitioner of the Accounts Section).
    default_scope_type = models.CharField(max_length=12, choices=ScopeType.choices, default=ScopeType.NONE)
    default_org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    permissions = models.ManyToManyField(Permission, through="RolePermission", related_name="roles")

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_role_code_per_org"),
        ]

    def __str__(self) -> str:
        return self.code


class RolePermission(BaseModel):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="role_permissions")
    permission = models.ForeignKey(Permission, on_delete=models.PROTECT, related_name="role_permissions")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["role", "permission"], name="uniq_role_permission")]


class RoleAssignment(BaseModel, OrgOwnedModel):
    """A user holds a role in an organization: the role's scope (INHERIT) or an override. Revoked, never deleted."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="role_assignments")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    scope_mode = models.CharField(max_length=12, choices=ScopeMode.choices, default=ScopeMode.INHERIT)
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    valid_from = models.DateField(null=True, blank=True)  # inclusive, Asia/Dhaka calendar day
    valid_to = models.DateField(null=True, blank=True)  # inclusive
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)  # False = revoked
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "user", "is_active"], name="idx_assignment_user_org")]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user", "role", "scope_mode", "org_unit", "valid_from", "valid_to"],
                condition=models.Q(is_active=True),
                nulls_distinct=False,
                name="uniq_active_assignment",
            ),
            models.CheckConstraint(
                condition=~Q(scope_mode="ORG_UNIT") | Q(org_unit__isnull=False), name="assignment_org_unit_needs_unit"
            ),
            models.CheckConstraint(
                condition=Q(valid_from__isnull=True)
                | Q(valid_to__isnull=True)
                | Q(valid_to__gte=models.F("valid_from")),
                name="assignment_valid_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} {self.role_id} {self.scope_mode}"


class RoleWarehouseScope(BaseModel):
    """One warehouse of a role's default list (`default_scope_type` WAREHOUSES). Reached through its role, which is
    organization-owned, so it has no organization of its own (like `RolePermission`). The service checks that the
    warehouse belongs to the role's organization."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="warehouse_links")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["role", "warehouse"], name="uniq_role_warehouse_scope")]


class RoleAssignmentWarehouse(BaseModel):
    """One warehouse an assignment names: of its own list (`scope_mode` WAREHOUSES), or added to / taken out of its
    organization unit (`scope_mode` ORG_UNIT, `excluded`). Replaced as a whole when the assignment's scope changes;
    the assignment's audit entries keep the earlier lists."""

    assignment = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="warehouse_links")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    excluded = models.BooleanField(default=False)  # CR-104: a warehouse of the unit this assignment does not reach

    class Meta:
        constraints = [models.UniqueConstraint(fields=["assignment", "warehouse"], name="uniq_assignment_warehouse")]
