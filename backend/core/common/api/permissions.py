from typing import TYPE_CHECKING

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

if TYPE_CHECKING:  # importing views at runtime is circular (DRF resolves this class while loading its own views)
    from rest_framework.views import APIView


class DenyAll(BasePermission):
    """Default permission class: a view with no explicit permission classes is closed (AGENTS.md invariant 13)."""

    def has_permission(self, request: Request, view: "APIView") -> bool:
        return False


class IsAuthenticatedUser(BasePermission):
    """Any signed-in, active user. Use only for endpoints that need no business permission (e.g. `/me/`)."""

    def has_permission(self, request: Request, view: "APIView") -> bool:
        user = request.user
        return user is not None and bool(user.is_authenticated)
