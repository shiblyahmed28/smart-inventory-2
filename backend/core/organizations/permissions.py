"""Permission codes of the organizations app and the one DRF class that is not a plain `RequiresPermission`.

The organization-scoped endpoints (units, cost centres, fiscal years, memberships) use `core.rbac.api.permissions`
with the codes below. `/organizations/` is different: the organization is the object, so no `X-Organization-Id` is
needed. Everyone signed in sees the organizations they belong to; changing one needs `orgs.organization.manage` *in
that organization*; creating the first ones needs a super admin (there is no organization to hold the permission in).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request

from core.rbac import selectors as rbac_selectors
from core.rbac.registry import PermissionDef, register

register(
    "organizations",
    PermissionDef("orgs.organization.manage", "Manage organizations", "প্রতিষ্ঠান ব্যবস্থাপনা", sensitive=True),
    PermissionDef("orgs.unit.manage", "Manage organization units and cost centres", "সাংগঠনিক ইউনিট ব্যবস্থাপনা"),
)

if TYPE_CHECKING:
    from rest_framework.views import APIView

MANAGE_ORGANIZATION = "orgs.organization.manage"
MANAGE_UNIT = "orgs.unit.manage"


class OrganizationAccess(BasePermission):
    """Read: any signed-in user (the queryset shows only their organizations). Create, deactivate, reactivate: super
    admin. Change: the permission in that organization (checked on the object, which is also what makes other
    organizations a 404)."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method == "POST" and getattr(view, "action", None) == "create":
            return bool(getattr(user, "is_super_admin", False))
        return True

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        if request.method in SAFE_METHODS:
            return True
        if getattr(view, "action", None) in (
            "destroy",
            "reactivate",
        ):  # switching an organization off locks everyone out
            return bool(getattr(request.user, "is_super_admin", False))
        return rbac_selectors.effective_scope(request.user, obj, MANAGE_ORGANIZATION).granted  # type: ignore[arg-type]
