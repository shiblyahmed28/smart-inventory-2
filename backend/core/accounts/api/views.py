import uuid
from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.common.api.permissions import IsAuthenticatedUser
from core.common.exceptions import ValidationFailed
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.context import try_resolve_organization
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors
from core.rbac.api import serializers as rbac_serializers

from .. import selectors, services
from ..models import Employee, User
from .serializers import (
    EffectiveAccessSerializer,
    EmployeeSerializer,
    EmployeeUpdateSerializer,
    MeSerializer,
    PreferencesSerializer,
    UserCreateResultSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


class MeView(APIView):
    """The signed-in user. Needs authentication only; it exposes nothing but the caller's own record."""

    permission_classes = [IsAuthenticatedUser]
    pagination_class = None

    @extend_schema(responses=MeSerializer, operation_id="me_retrieve")
    def get(self, request: Request) -> Response:
        user = _actor(request)
        payload = selectors.me_payload(user)
        organization = try_resolve_organization(request)  # the header, else the default; none: no permissions to list
        payload["permissions_organization"] = organization.pk if organization else None
        payload["permissions"] = rbac_selectors.permission_payload(user, organization) if organization else []
        return Response(MeSerializer(payload).data)


class MePreferencesView(APIView):
    """The caller's own preferences: any signed-in user, only their own."""

    permission_classes = [IsAuthenticatedUser]
    pagination_class = None

    @extend_schema(responses=PreferencesSerializer, operation_id="me_preferences_retrieve")
    def get(self, request: Request) -> Response:
        return Response(selectors.preferences_payload(selectors.get_preferences(_actor(request))))

    @extend_schema(request=PreferencesSerializer, responses=PreferencesSerializer, operation_id="me_preferences_update")
    def patch(self, request: Request) -> Response:
        preferences = services.update_preferences(
            _actor(request), _validated(PreferencesSerializer, request, partial=True)
        )
        return Response(selectors.preferences_payload(preferences))


def user_payload(user: User) -> dict[str, Any]:
    employees = getattr(user, "org_employees", [])
    return {
        "id": user.pk,
        "username": user.username,
        "email": user.email,
        "display_name": user.display_name,
        "is_active": user.is_active,
        "is_super_admin": user.is_super_admin,
        "last_login_at": user.last_login_at,
        **selectors.profile_payload(user),
        "employee": employees[0].pk if employees else None,
    }


class UserViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    """Users of the active organization. There is no DELETE: users are deactivated, never deleted (invariant 14)."""

    serializer_class = UserSerializer
    queryset = User.objects.none()
    filter_fields = ("username", "email", "is_active")
    search_fields = ("username", "email", "display_name")
    ordering_fields = ("username", "display_name", "last_login_at")
    required_permission = {
        "list": "users.user.view", "retrieve": "users.user.view", "effective_access": "users.user.view",
        "create": "users.user.create", "partial_update": "users.user.edit", "deactivate": "users.user.deactivate",
        "reactivate": "users.user.deactivate", "reset_password": "users.user.reset_password",
    }  # fmt: skip
    scope_field = "profile__org_unit_id"  # a user is "in" the unit of their profile
    http_method_names = ["get", "post", "patch", "head", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.users_of(organization)

    def get_serializer_class(self) -> Any:
        return {"create": UserCreateSerializer, "partial_update": UserUpdateSerializer}.get(self.action, UserSerializer)

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        queryset = self.filter_queryset(self.get_queryset())
        role = request.query_params.get("role")
        if role:  # ?role=<role id>: only the users who hold that role here
            try:
                role_id = uuid.UUID(role)
            except ValueError:
                raise ValidationFailed(
                    details=[{"field": "role", "code": "invalid", "message": "Invalid value."}]
                ) from None
            queryset = queryset.filter(pk__in=rbac_selectors.user_ids_with_role(self.organization(), role_id))
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response([UserSerializer(user_payload(u)).data for u in page or []])

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(UserSerializer(user_payload(self.get_object())).data)

    @extend_schema(request=UserCreateSerializer, responses={201: UserCreateResultSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        organization = self.organization()
        data = _validated(UserCreateSerializer, request)
        self.ensure_unit_in_scope(data.get("org_unit"), "org_unit")
        user, invite_sent = services.create_user(_actor(request), organization, data)
        created = selectors.users_of(organization).get(pk=user.pk)
        return Response(
            UserCreateResultSerializer({**user_payload(created), "invite_sent": invite_sent}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(request=UserUpdateSerializer, responses=UserSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        organization = self.organization()
        target = self.get_object()  # 404 first for a user outside the scope
        data = _validated(UserUpdateSerializer, request, partial=True)
        if "org_unit" in data:
            self.ensure_unit_in_scope(data["org_unit"], "org_unit")
        user = services.update_user(_actor(request), organization, target, data)
        return Response(UserSerializer(user_payload(selectors.users_of(organization).get(pk=user.pk))).data)

    def _reload(self, user: User) -> Response:
        return Response(UserSerializer(user_payload(selectors.users_of(self.organization()).get(pk=user.pk))).data)

    @extend_schema(request=None, responses=EffectiveAccessSerializer)
    @action(detail=True, methods=["get"], url_path="effective-access")
    def effective_access(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """What the user may do in the active organization, and which assignments give it."""
        user = self.get_object()
        organization = self.organization()
        assignments = rbac_selectors.active_assignments_of(user, organization)
        return Response(
            EffectiveAccessSerializer(
                {
                    "user": user.pk,
                    "organization": organization.pk,
                    "is_super_admin": user.is_super_admin,
                    "assignments": rbac_serializers.assignment_payloads(assignments),
                    "permissions": rbac_selectors.permission_payload(user, organization),
                }
            ).data
        )

    @extend_schema(request=None, responses=UserSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._reload(
            services.deactivate_user(_actor(request), self.get_object(), organization=self.organization())
        )

    @extend_schema(request=None, responses=UserSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._reload(
            services.reactivate_user(_actor(request), self.get_object(), organization=self.organization())
        )

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        services.send_reset_password(_actor(request), self.get_object(), organization=self.organization())
        return Response(status=status.HTTP_204_NO_CONTENT)


class EmployeeViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = EmployeeSerializer
    queryset = Employee.objects.none()
    filter_fields = ("employee_no", "org_unit", "user", "is_active")
    search_fields = ("employee_no", "name_en", "name_bn", "email", "phone")
    ordering_fields = ("employee_no", "name_en")
    required_permission = {
        "list": "users.employee.view", "retrieve": "users.employee.view", "create": "users.employee.manage",
        "partial_update": "users.employee.manage", "destroy": "users.employee.manage",
        "reactivate": "users.employee.manage",
    }  # fmt: skip
    scope_field = "org_unit_id"

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.employees_of(organization)

    def get_serializer_class(self) -> Any:
        return EmployeeUpdateSerializer if self.action in ("partial_update", "update") else EmployeeSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(EmployeeSerializer, request)
        self.ensure_unit_in_scope(data.get("org_unit"), "org_unit")
        employee = services.create_employee(_actor(request), self.organization(), data)
        return Response(EmployeeSerializer(employee).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        target = self.get_object()
        data = _validated(EmployeeUpdateSerializer, request, partial=True)
        if "org_unit" in data:
            self.ensure_unit_in_scope(data["org_unit"], "org_unit")
        employee = services.update_employee(_actor(request), self.organization(), target, data)
        return Response(EmployeeSerializer(employee).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates (masters are never deleted)."""
        return Response(
            EmployeeSerializer(services.set_employee_active(_actor(request), self.get_object(), False)).data
        )

    @extend_schema(request=None, responses=EmployeeSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(EmployeeSerializer(services.set_employee_active(_actor(request), self.get_object(), True)).data)
