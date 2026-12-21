"""Permission codes of the RBAC app (docs/modules/rbac.md catalogue)."""

from .registry import PermissionDef, register

register(
    "rbac",
    PermissionDef("rbac.role.view", "View roles", "ভূমিকা দেখা", alias="ROLE_VIEW"),
    PermissionDef("rbac.role.create", "Create roles", "ভূমিকা তৈরি", sensitive=True, alias="ROLE_CREATE"),
    PermissionDef("rbac.role.edit", "Edit roles", "ভূমিকা সম্পাদনা", sensitive=True, alias="ROLE_EDIT"),
    PermissionDef(
        "rbac.assignment.manage", "Assign roles inside own scope", "নিজের পরিসরে ভূমিকা প্রদান", sensitive=True
    ),
)
