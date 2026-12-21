"""Thin views: audit log, login history, sessions and force logout."""

from __future__ import annotations

from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.accounts import selectors as account_selectors
from core.accounts.models import User
from core.common.api.filters import WhitelistFilterBackend
from core.common.api.pagination import CursorPagination
from core.common.api.permissions import IsAuthenticatedUser
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization
from core.rbac.scope import NO_ACCESS

from .. import selectors
from ..models import ApiSession, AuditLog, LoginEvent
from ..services import sessions as session_services
from . import serializers as s

FORCE_LOGOUT = "users.session.force_logout"


class NewestFirst(CursorPagination):
    ordering = "-id"  # UUIDv7


class NewestEventFirst(CursorPagination):
    ordering = "-at"


class LastSeenFirst(CursorPagination):
    ordering = "-last_seen_at"


def _actor(request: Request) -> User:
    return cast(User, request.user)


class AuditLogViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    """The active organization's audit entries. A unit-scoped reader sees the entries about their units."""

    serializer_class = s.AuditLogSerializer
    queryset = AuditLog.objects.none()
    pagination_class = NewestFirst
    filter_backends = [WhitelistFilterBackend]
    filter_fields = ("action", "object_type", "object_id", "actor")
    required_permission = {"list": "audit.log.view", "retrieve": "audit.log.view"}
    scope_field = "org_unit_id"
    http_method_names = ["get", "head", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        if self.request.query_params.get("scope") == "system" and _actor(self.request).is_super_admin:
            return selectors.system_audit_logs()
        return selectors.audit_logs(organization)


class LoginEventViewSet(mixins.ListModelMixin, OrgScopedViewSet):
    """Sign-ins, failures and sign-outs of the people the caller's scope reaches."""

    serializer_class = s.LoginEventSerializer
    queryset = LoginEvent.objects.none()
    pagination_class = NewestEventFirst
    filter_backends = [WhitelistFilterBackend]
    filter_fields = ("user", "event_type")
    required_permission = {"list": "audit.login.view"}
    http_method_names = ["get", "head", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.login_events(_actor(self.request), organization, self.current_scope() or NO_ACCESS)


class SessionViewSet(mixins.ListModelMixin, OrgScopedViewSet):
    """Open API sessions of the people the caller's scope reaches, and ending one of them."""

    serializer_class = s.ApiSessionSerializer
    queryset = ApiSession.objects.none()
    pagination_class = LastSeenFirst
    filter_backends = [WhitelistFilterBackend]
    filter_fields = ("user",)
    required_permission = {"list": FORCE_LOGOUT, "force_logout": FORCE_LOGOUT}
    http_method_names = ["get", "post", "head", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        found = selectors.sessions(_actor(self.request), organization, self.current_scope() or NO_ACCESS)
        # An ended session stays addressable, so a force logout that answered 503 can be repeated.
        return selectors.open_only(found) if self.action == "list" else found

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post"], url_path="force-logout")
    def force_logout(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        session_services.force_logout_session(_actor(request), self.organization(), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserForceLogoutViewSet(OrgScopedViewSet):
    """`POST /users/{id}/force-logout/`: end every session of one person."""

    serializer_class = s.ApiSessionSerializer
    queryset = User.objects.none()
    required_permission = {"force_logout": FORCE_LOGOUT}
    scope_field = "profile__org_unit_id"
    http_method_names = ["post", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        return account_selectors.users_of(organization)

    @extend_schema(request=None, responses={204: None}, operation_id="users_force_logout_create")
    @action(detail=True, methods=["post"], url_path="force-logout")
    def force_logout(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        session_services.force_logout_user(_actor(request), self.organization(), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class MySessionViewSet(mixins.ListModelMixin, GenericViewSet):
    """The caller's own open sessions. Any signed-in user; only their own rows exist here."""

    permission_classes = [IsAuthenticatedUser]
    serializer_class = s.ApiSessionSerializer
    queryset = ApiSession.objects.none()
    pagination_class = LastSeenFirst
    filter_backends = [WhitelistFilterBackend]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return ApiSession.objects.none()
        own = selectors.own_sessions(_actor(self.request))
        return selectors.open_only(own) if self.action == "list" else own

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post"])
    def end(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        session_services.end_own_session(_actor(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyLoginEventViewSet(mixins.ListModelMixin, GenericViewSet):
    """The caller's own login history."""

    permission_classes = [IsAuthenticatedUser]
    serializer_class = s.LoginEventSerializer
    queryset = LoginEvent.objects.none()
    pagination_class = NewestEventFirst
    filter_backends = [WhitelistFilterBackend]
    filter_fields = ("event_type",)
    http_method_names = ["get", "head", "options"]

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return LoginEvent.objects.none()
        return selectors.own_login_events(_actor(self.request))
