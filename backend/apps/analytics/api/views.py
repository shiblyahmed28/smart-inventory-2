"""Dashboards and widget data (8.1). Thin: the registry is `widgets.py`, the numbers come from `services/`."""

from __future__ import annotations

from typing import Any

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.common.exceptions import NotFoundError, PermissionDeniedError
from core.organizations.api.views import OrgScopedViewSet
from core.rbac.api.permissions import ANY_MEMBER
from core.rbac.selectors import effective_scope

from .. import selectors, widgets
from ..services import data, layouts
from . import serializers as s

MANAGE = "analytics.dashboard.manage"


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)  # RequiresPermission lets nobody else through
    return request.user


def _dashboard(code: str) -> widgets.Dashboard:
    found = widgets.DASHBOARDS.get(code)
    if found is None:
        raise NotFoundError()
    return found


class DashboardViewSet(OrgScopedViewSet):
    """The list needs one of the two dashboard permissions and shows the dashboards they open."""

    serializer_class = s.LayoutSerializer

    @property
    def required_permission(self) -> dict[str, str]:
        found = widgets.DASHBOARDS.get(str(getattr(self, "kwargs", {}).get("code", "")))
        own = found.permission if found else ANY_MEMBER  # an unknown code is a 404, not a 403
        return {"list": self._list_permission(), "save": own, "reset": own, "save_role": MANAGE}

    def _list_permission(self) -> str:
        request = getattr(self, "request", None)
        organization = getattr(request, "organization", None)
        if request is None or organization is None:
            return widgets.VIEW
        managing = effective_scope(_actor(request), organization, widgets.MANAGEMENT).granted
        seeing = effective_scope(_actor(request), organization, widgets.VIEW).granted
        return widgets.MANAGEMENT if managing and not seeing else widgets.VIEW

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        shown = selectors.dashboards_of(_actor(request), self.organization())
        return Response({"results": shown})

    def _layout(self, request: Request, serializer: type[s.LayoutSerializer]) -> dict[str, Any]:
        checked = serializer(data=request.data)
        checked.is_valid(raise_exception=True)
        given = dict(checked.validated_data)
        given["layout"] = [dict(x) for x in given["layout"]]
        if "filters" in given:
            given["filters"] = s.plain(given["filters"])
        return given

    @extend_schema(request=s.LayoutSerializer, responses={204: None})
    def save(self, request: Request, code: str) -> Response:
        layouts.save_own(
            _actor(request), self.organization(), _dashboard(code), self._layout(request, s.LayoutSerializer)
        )
        return Response(status=204)

    @extend_schema(request=None, responses={204: None})
    def reset(self, request: Request, code: str) -> Response:
        layouts.reset_own(_actor(request), self.organization(), _dashboard(code))
        return Response(status=204)

    @extend_schema(request=s.RoleLayoutSerializer, responses={204: None})
    def save_role(self, request: Request, code: str) -> Response:
        scope = effective_scope(_actor(request), self.organization(), MANAGE)
        if not scope.everything:
            raise PermissionDeniedError(
                "This needs the permission for the whole organization.",
                message_bn="এর জন্য পুরো প্রতিষ্ঠানের অনুমতি প্রয়োজন।",
                code="scope_too_narrow",
            )
        given = self._layout(request, s.RoleLayoutSerializer)
        role = given.pop("role")
        layouts.save_for_role(_actor(request), self.organization(), _dashboard(code), role, given)
        return Response(status=204)


class WidgetViewSet(OrgScopedViewSet):
    serializer_class = s.FilterSerializer

    @property
    def required_permission(self) -> str:
        found = widgets.WIDGETS.get(str(self.kwargs.get("code", "")))
        return found.permission if found else ANY_MEMBER

    @extend_schema(
        parameters=[
            OpenApiParameter("date_from", OpenApiTypes.DATE),
            OpenApiParameter("date_to", OpenApiTypes.DATE),
            OpenApiParameter("warehouse", OpenApiTypes.UUID, many=True),
            OpenApiParameter("category", OpenApiTypes.UUID),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def data(self, request: Request, code: str) -> Response:
        if code not in widgets.WIDGETS:
            raise NotFoundError()
        given: dict[str, Any] = {k: v for k, v in request.query_params.items() if k != "warehouse"}
        if "warehouse" in request.query_params:
            given["warehouses"] = request.query_params.getlist("warehouse")
        checked = s.FilterSerializer(data=given)
        checked.is_valid(raise_exception=True)
        return Response(data.widget_data(_actor(request), self.organization(), code, dict(checked.validated_data)))
