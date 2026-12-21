"""Thin views for permissions, roles and role assignments. Rules live in `services.py` (guards included)."""

from __future__ import annotations

from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.accounts.models import User
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization

from .. import selectors, services
from ..models import Permission, Role, RoleAssignment
from . import serializers as s
from .permissions import RequiresPermission


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


class PermissionViewSet(mixins.ListModelMixin, GenericViewSet):
    """The registered permission codes (global, read only): what the role editor offers."""

    permission_classes = [RequiresPermission]
    required_permission = {"list": "rbac.role.view"}
    serializer_class = s.PermissionSerializer
    queryset = Permission.objects.none()
    filter_fields = ("module", "is_sensitive", "code")
    search_fields = ("code", "name_en", "name_bn", "alias")
    ordering_fields = ("code", "module")
    pagination_class = None

    def get_queryset(self) -> Any:
        return selectors.permissions()


class RoleViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.RoleSerializer
    queryset = Role.objects.none()
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]  # put: /roles/{id}/permissions/
    filter_fields = ("code", "is_system", "is_active", "default_scope_type")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en")
    required_permission = {
        "list": "rbac.role.view", "retrieve": "rbac.role.view", "permissions_list": "rbac.role.view",
        "create": "rbac.role.create", "partial_update": "rbac.role.edit", "destroy": "rbac.role.edit",
        "reactivate": "rbac.role.edit", "permissions_replace": "rbac.role.edit",
    }  # fmt: skip

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.roles(organization)

    def get_serializer_class(self) -> Any:
        return s.RoleUpdateSerializer if self.action in ("partial_update", "update") else s.RoleSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        role = services.create_role(_actor(request), self.organization(), _validated(s.RoleSerializer, request))
        return Response(s.RoleSerializer(role).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.RoleUpdateSerializer, request, partial=True)
        return Response(s.RoleSerializer(services.update_role(_actor(request), self.get_object(), data)).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates (roles are never deleted)."""
        return Response(s.RoleSerializer(services.set_role_active(_actor(request), self.get_object(), False)).data)

    @extend_schema(request=None, responses=s.RoleSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(s.RoleSerializer(services.set_role_active(_actor(request), self.get_object(), True)).data)

    @extend_schema(responses=s.RolePermissionsSerializer, operation_id="roles_permissions_retrieve")
    def permissions_list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response({"permissions": selectors.role_permission_codes(self.get_object())})

    @extend_schema(
        request=s.RolePermissionsSerializer,
        responses=s.RolePermissionsSerializer,
        operation_id="roles_permissions_replace",
    )
    def permissions_replace(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.RolePermissionsSerializer, request)
        role = services.update_role(_actor(request), self.get_object(), {"permissions": data["permissions"]})
        return Response({"permissions": selectors.role_permission_codes(role)})


class RoleAssignmentViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.RoleAssignmentOutSerializer
    queryset = RoleAssignment.objects.none()
    filter_fields = ("user", "role", "scope_mode", "is_active")
    ordering_fields = ("created_at", "valid_to")
    scope_field = "user__profile__org_unit_id"  # a unit-scoped viewer sees the assignments of the people in their units
    required_permission = {
        "list": "rbac.role.view", "retrieve": "rbac.role.view", "create": "rbac.assignment.manage",
        "partial_update": "rbac.assignment.manage", "destroy": "rbac.assignment.manage",
    }  # fmt: skip

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.assignments(organization)

    def get_serializer_class(self) -> Any:
        return {"create": s.RoleAssignmentSerializer, "partial_update": s.RoleAssignmentUpdateSerializer}.get(
            self.action, s.RoleAssignmentOutSerializer
        )

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(
            [s.RoleAssignmentOutSerializer(row).data for row in s.assignment_payloads(page or [])]
        )

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(s.RoleAssignmentOutSerializer(s.assignment_payload(self.get_object())).data)

    @extend_schema(request=s.RoleAssignmentSerializer, responses={201: s.RoleAssignmentOutSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        assignment = services.assign_role(
            _actor(request), self.organization(), _validated(s.RoleAssignmentSerializer, request)
        )
        return Response(
            s.RoleAssignmentOutSerializer(s.assignment_payload(assignment)).data, status=status.HTTP_201_CREATED
        )

    @extend_schema(request=s.RoleAssignmentUpdateSerializer, responses=s.RoleAssignmentOutSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.RoleAssignmentUpdateSerializer, request, partial=True)
        assignment = services.update_assignment(_actor(request), self.get_object(), data)
        return Response(s.RoleAssignmentOutSerializer(s.assignment_payload(assignment)).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Revokes (the row stays for history)."""
        assignment = services.revoke_assignment(_actor(request), self.get_object())
        return Response(s.RoleAssignmentOutSerializer(s.assignment_payload(assignment)).data)
