"""`require_module("procurement")`: a DRF permission class that makes a module's endpoints not exist while it is off.

Put it before `RequiresPermission`::

    permission_classes = [require_module("procurement"), RequiresPermission]
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from core.common.exceptions import NotFoundError
from core.organizations.context import attach_organization

from .. import registry, selectors

if TYPE_CHECKING:
    from rest_framework.views import APIView


def require_module(key: str) -> type[BasePermission]:
    class _ModuleEnabled(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            if not (request.user and request.user.is_authenticated):
                return False
            registry.module(key)  # an unregistered key is a programming error
            organization = attach_organization(request)
            if not selectors.module_enabled(key, organization):
                raise NotFoundError()
            return True

    _ModuleEnabled.__name__ = f"RequireModule[{key}]"
    return _ModuleEnabled
