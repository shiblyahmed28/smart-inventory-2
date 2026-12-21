"""Thin views for Master Settings, module flags, terminology and number series."""

from __future__ import annotations

from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization
from core.rbac.api.permissions import ANY_MEMBER

from .. import display_units, registry, selectors, services
from ..models import NumberSeries, TerminologyOverride
from . import serializers as s

VIEW = "settings.config.view"
MANAGE = "settings.config.manage"


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


class SettingViewSet(OrgScopedViewSet):
    """Every setting as it resolves for the active organization, and changing one."""

    serializer_class = s.SettingSerializer
    pagination_class = None
    filter_backends = []
    required_permission = {"list": VIEW, "retrieve": VIEW, "update": MANAGE}
    http_method_names = ["get", "put", "head", "options"]

    def _describe(self, key: str) -> Response:
        if not registry.is_registered(key):
            raise NotFoundError()
        return Response(s.SettingSerializer(selectors.describe(registry.definition(key), self.organization())).data)

    @extend_schema(responses=s.SettingSerializer(many=True))
    def list(self, request: Request) -> Response:
        rows = [selectors.describe(d, self.organization()) for d in registry.definitions()]
        return Response(s.SettingSerializer(rows, many=True).data)

    @extend_schema(responses=s.SettingSerializer, operation_id="settings_retrieve_by_key")
    def retrieve(self, request: Request, key: str) -> Response:
        return self._describe(key)

    @extend_schema(request=s.SettingChangeSerializer, responses=s.SettingSerializer)
    def update(self, request: Request, key: str) -> Response:
        if not registry.is_registered(key):
            raise NotFoundError()
        data = _validated(s.SettingChangeSerializer, request)
        services.change_setting(_actor(request), self.organization(), key, data["level"], data["value"])
        return self._describe(key)


class DisplaySettingsViewSet(OrgScopedViewSet):
    """How the interface shows dates and digits in the active organization. Every member reads it; nothing else of
    the registry is exposed here."""

    serializer_class = s.DisplaySettingsSerializer
    pagination_class = None
    filter_backends = []
    required_permission = {"list": ANY_MEMBER}
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses=s.DisplaySettingsSerializer, operation_id="display_settings_retrieve")
    def list(self, request: Request) -> Response:
        organization = self.organization()
        return Response(
            {
                "date_format": selectors.get("org.date_format", org=organization),
                "bangla_digits": selectors.get("org.bangla_digits", org=organization),
                "bangla_numbers": selectors.bangla_number_shapes(organization),
                "ft_in_units": display_units.ft_in_units(organization),
            }
        )


class FeatureFlagViewSet(OrgScopedViewSet):
    """Which modules are on for the active organization. Every member may read it (menus depend on it)."""

    serializer_class = s.FeatureFlagSerializer
    pagination_class = None
    filter_backends = []
    required_permission = {"list": ANY_MEMBER, "update": MANAGE}
    http_method_names = ["get", "put", "head", "options"]

    @extend_schema(responses=s.FeatureFlagSerializer(many=True))
    def list(self, request: Request) -> Response:
        rows = [selectors.describe_module(m.key, self.organization()) for m in registry.modules()]
        return Response(s.FeatureFlagSerializer(rows, many=True).data)

    @extend_schema(request=s.FeatureFlagChangeSerializer, responses=s.FeatureFlagSerializer)
    def update(self, request: Request, key: str) -> Response:
        if not registry.is_module(key):
            raise NotFoundError()
        data = _validated(s.FeatureFlagChangeSerializer, request)
        services.change_module(_actor(request), self.organization(), key, data["level"], data["enabled"])
        return Response(s.FeatureFlagSerializer(selectors.describe_module(key, self.organization())).data)


class TerminologyViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    """The organization's own wording of UI labels. Every member reads it (it is the i18n overlay)."""

    serializer_class = s.TerminologySerializer
    queryset = TerminologyOverride.objects.none()
    pagination_class = None
    filter_fields = ("key",)
    required_permission = {
        "list": ANY_MEMBER, "retrieve": ANY_MEMBER, "create": MANAGE, "partial_update": MANAGE, "destroy": MANAGE,
    }  # fmt: skip

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.terminology(organization)

    @extend_schema(request=s.TerminologySerializer, responses={201: s.TerminologySerializer})
    def create(self, request: Request) -> Response:
        term = services.create_term(_actor(request), self.organization(), _validated(s.TerminologySerializer, request))
        return Response(s.TerminologySerializer(term).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.TerminologyUpdateSerializer, responses=s.TerminologySerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        target = self.get_object()
        data = _validated(s.TerminologyUpdateSerializer, request, partial=True)
        return Response(s.TerminologySerializer(services.update_term(_actor(request), target, data)).data)

    @extend_schema(request=None, responses={204: None})
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Removes the override (the row is deactivated); the label goes back to the product's wording."""
        services.remove_term(_actor(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class NumberSeriesViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    serializer_class = s.NumberSeriesSerializer
    queryset = NumberSeries.objects.none()
    filter_fields = ("doc_type",)
    ordering_fields = ("doc_type", "created_at")
    required_permission = {"list": VIEW, "retrieve": VIEW, "create": MANAGE, "partial_update": MANAGE}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.number_series(organization)

    @extend_schema(request=s.NumberSeriesSerializer, responses={201: s.NumberSeriesSerializer})
    def create(self, request: Request) -> Response:
        data = _validated(s.NumberSeriesSerializer, request)
        series = services.create_series(_actor(request), self.organization(), data)
        return Response(s.NumberSeriesSerializer(series).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.NumberSeriesUpdateSerializer, responses=s.NumberSeriesSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        target = self.get_object()
        data = _validated(s.NumberSeriesUpdateSerializer, request, partial=True)
        return Response(s.NumberSeriesSerializer(services.update_series(_actor(request), target, data)).data)
