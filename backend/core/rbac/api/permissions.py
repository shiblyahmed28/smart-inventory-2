"""DRF layer of the authorization engine (D-008, D-035).

A view declares what it needs with `required_permission` (one code, or a dict by action / HTTP method) and uses
`permission_classes = [RequiresPermission]`. The class resolves the active organization (403 `organization_forbidden`),
asks `effective_scope()`, answers 403 when the permission is not held, and leaves the `Scope` on `request.scope`.
`ScopedQuerysetMixin` then limits querysets to that scope, so an object outside it is a 404.

    class ThingViewSet(ScopedQuerysetMixin, GenericViewSet):
        permission_classes = [RequiresPermission]
        required_permission = {"list": "things.thing.view", "create": "things.thing.manage"}
        scope_field = "org_unit_id"

Fail closed: an action missing from the dict is denied. `ANY_MEMBER` marks data every member of the organization may
read (the organization structure used by pickers); it only needs the organization context.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from django.db.models import QuerySet
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from core.common.exceptions import ValidationFailed
from core.organizations.context import attach_organization
from core.rbac import selectors
from core.rbac.scope import Scope

if TYPE_CHECKING:
    from rest_framework.views import APIView

ANY_MEMBER = "@member"


def required_code(view: Any, request: Request) -> tuple[bool, str | None]:
    """(known, code) for this request. `known` False: the view has no mapping for it (denied)."""
    declared = getattr(view, "required_permission", None)
    if declared is None:
        return False, None
    if isinstance(declared, str):
        return True, declared
    key = getattr(view, "action", None) or (request.method or "get").lower()
    if key in declared:
        return True, declared[key]
    return False, None


class RequiresPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        organization = attach_organization(request)  # 403 organization_forbidden / 400 malformed header
        if getattr(view, "action", "unset") is None:
            return True  # an HTTP method the view does not serve: DRF answers 405
        known, code = required_code(view, request)
        if not known:
            return False
        request.scope = None  # type: ignore[attr-defined]
        if code == ANY_MEMBER:
            return True
        assert code is not None
        scope = selectors.effective_scope(request.user, organization, code)  # type: ignore[arg-type]
        request.scope = scope  # type: ignore[attr-defined]
        return scope.granted


def HasPermission(code: str) -> type[BasePermission]:
    """A permission class for one code, for views that need no action mapping."""

    class _HasPermission(RequiresPermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            view.required_permission = code  # type: ignore[attr-defined]
            return super().has_permission(request, view)

    _HasPermission.__name__ = f"HasPermission[{code}]"
    return _HasPermission


class ScopedQuerysetMixin:
    """Limits a queryset to what `request.scope` reaches. Objects outside it are not found (404).

    `scope_field` is the lookup that leads to the object's organization unit id (e.g. `org_unit_id`); `warehouse_field`
    the lookup to the object's warehouse id (`id` on a warehouse, `warehouse_id` on its locations): warehouse-owned data
    is filtered by the warehouses the scope lists, which include the warehouses of its units. With neither the data is
    organization-level and the permission alone decides. A scope that holds the permission but reaches nothing sees
    nothing.
    """

    scope_field: str | None = None
    warehouse_field: str | None = None

    def current_scope(self) -> Scope | None:
        return getattr(getattr(self, "request", None), "scope", None)

    def apply_scope(self, queryset: QuerySet[Any]) -> QuerySet[Any]:
        scope = self.current_scope()
        if scope is None or scope.everything:
            return queryset
        if self.warehouse_field is not None:
            return queryset.filter(**{f"{self.warehouse_field}__in": scope.warehouse_ids})
        if self.scope_field is None:
            return queryset
        return queryset.filter(**{f"{self.scope_field}__in": scope.org_unit_ids})

    def ensure_unit_in_scope(self, unit_id: uuid.UUID | None, field: str) -> None:
        """For writes that put an object into a unit: the unit must be inside the caller's scope."""
        scope = self.current_scope()
        if scope is None or scope.everything or self.scope_field is None:
            return
        if unit_id is None or unit_id not in scope.org_unit_ids:
            raise ValidationFailed(
                "Organization unit not found.",
                message_bn="সাংগঠনিক ইউনিট পাওয়া যায়নি।",
                details=[{"field": field, "code": "not_found", "message": "Organization unit not found."}],
            )
