"""Thin views: a person's own notifications, and the administration of rules, wording and SMTP settings."""

from __future__ import annotations

import uuid
from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization
from core.rbac.api.permissions import ANY_MEMBER

from .. import registry, selectors, services
from ..models import Notification, NotificationDelivery, NotificationRule, NotificationTemplate
from . import serializers as s


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


class NotificationViewSet(mixins.ListModelMixin, OrgScopedViewSet):
    """The caller's own notifications in the active organization. Somebody else's notification is a 404."""

    serializer_class = s.NotificationSerializer
    queryset = Notification.objects.none()
    filter_fields = ("event_type",)
    ordering_fields = ("created_at",)
    required_permission = {"list": ANY_MEMBER, "unread_count": ANY_MEMBER, "read": ANY_MEMBER, "read_all": ANY_MEMBER}

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.of_user(organization, _actor(self.request))

    @extend_schema(responses=s.UnreadCountSerializer)
    def unread_count(self, request: Request) -> Response:
        return Response({"count": selectors.unread_count(self.organization(), _actor(request))})

    @extend_schema(request=None, responses=s.NotificationSerializer)
    def read(self, request: Request, pk: uuid.UUID) -> Response:
        return Response(s.NotificationSerializer(services.mark_read(self.get_object())).data)

    @extend_schema(request=None, responses={204: None})
    def read_all(self, request: Request) -> Response:
        services.mark_all_read(self.organization(), _actor(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventTypeViewSet(OrgScopedViewSet):
    serializer_class = s.EventTypeSerializer
    pagination_class = None
    filter_backends = []
    required_permission = {"list": services.RULES}
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses=s.EventTypeSerializer(many=True))
    def list(self, request: Request) -> Response:
        services.ensure_organization_wide(_actor(request), self.organization(), services.RULES)
        rows = [
            {
                "code": t.code,
                "module": t.module,
                "name_en": t.name_en,
                "name_bn": t.name_bn,
                "subject_only": t.subject_only,
                "variables": list(t.variables),
                "templates": {lang: {"subject": x.subject, "body": x.body} for lang, x in t.templates.items()},
            }
            for t in registry.all_types()
        ]
        return Response(s.EventTypeSerializer(rows, many=True).data)


class _AdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    def scoped_queryset(self, organization: Organization) -> Any:
        services.ensure_organization_wide(_actor(self.request), organization, services.RULES)
        return self.rows(organization)

    def rows(self, organization: Organization) -> Any:
        raise NotImplementedError


class RuleViewSet(_AdminViewSet):
    serializer_class = s.RuleSerializer
    queryset = NotificationRule.objects.none()
    filter_fields = ("event_type", "is_active")
    search_fields = ("name",)
    ordering_fields = ("event_type", "name", "created_at")
    required_permission = dict.fromkeys(
        ("list", "retrieve", "create", "partial_update", "destroy", "reactivate"), services.RULES
    )

    def rows(self, organization: Organization) -> Any:
        return selectors.rules(organization)

    @extend_schema(request=s.RuleSerializer, responses={201: s.RuleSerializer})
    def create(self, request: Request) -> Response:
        rule = services.create_rule(_actor(request), self.organization(), _validated(s.RuleSerializer, request))
        return Response(s.RuleSerializer(rule).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.RuleUpdateSerializer, responses=s.RuleSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        target = self.get_object()
        data = _validated(s.RuleUpdateSerializer, request, partial=True)
        return Response(s.RuleSerializer(services.update_rule(_actor(request), target, data)).data)

    @extend_schema(request=None, responses=s.RuleSerializer)
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Switches the rule off; it is kept."""
        return Response(s.RuleSerializer(services.set_rule_active(_actor(request), self.get_object(), False)).data)

    @extend_schema(request=None, responses=s.RuleSerializer)
    def reactivate(self, request: Request, pk: uuid.UUID) -> Response:
        return Response(s.RuleSerializer(services.set_rule_active(_actor(request), self.get_object(), True)).data)


class TemplateViewSet(_AdminViewSet):
    serializer_class = s.TemplateSerializer
    queryset = NotificationTemplate.objects.none()
    filter_fields = ("event_type", "channel", "language")
    ordering_fields = ("event_type", "created_at")
    required_permission = dict.fromkeys(
        ("list", "retrieve", "create", "partial_update", "destroy", "preview"), services.RULES
    )

    def rows(self, organization: Organization) -> Any:
        return selectors.templates(organization)

    @extend_schema(request=s.TemplatePreviewSerializer, responses=s.RenderedTemplateSerializer)
    def preview(self, request: Request) -> Response:
        data = _validated(s.TemplatePreviewSerializer, request)
        return Response(services.preview_template(_actor(request), self.organization(), data))

    @extend_schema(request=s.TemplateSerializer, responses={201: s.TemplateSerializer})
    def create(self, request: Request) -> Response:
        template = services.create_template(
            _actor(request), self.organization(), _validated(s.TemplateSerializer, request)
        )
        return Response(s.TemplateSerializer(template).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.TemplateUpdateSerializer, responses=s.TemplateSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        target = self.get_object()
        data = _validated(s.TemplateUpdateSerializer, request, partial=True)
        return Response(s.TemplateSerializer(services.update_template(_actor(request), target, data)).data)

    @extend_schema(request=None, responses={204: None})
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Removes the override; the product's own wording is used again."""
        services.remove_template(_actor(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeliveryViewSet(_AdminViewSet):
    serializer_class = s.DeliverySerializer
    queryset = NotificationDelivery.objects.none()
    filter_fields = ("event_type", "status", "rule")
    ordering_fields = ("created_at",)
    required_permission = {"list": services.RULES, "retrieve": services.RULES}
    http_method_names = ["get", "head", "options"]

    def rows(self, organization: Organization) -> Any:
        return selectors.deliveries(organization)


class EmailConfigViewSet(OrgScopedViewSet):
    """The active organization's SMTP settings (one per organization)."""

    serializer_class = s.EmailConfigSerializer
    pagination_class = None
    filter_backends = []
    required_permission = dict.fromkeys(("retrieve", "update", "test"), services.EMAIL)
    http_method_names = ["get", "put", "post", "head", "options"]

    def _current(self) -> Response:
        return Response(s.EmailConfigSerializer(services.email_configuration(self.organization())).data)

    @extend_schema(responses=s.EmailConfigSerializer)
    def retrieve(self, request: Request) -> Response:
        services.ensure_organization_wide(_actor(request), self.organization(), services.EMAIL)
        return self._current()

    @extend_schema(request=s.EmailConfigWriteSerializer, responses=s.EmailConfigSerializer)
    def update(self, request: Request) -> Response:
        data = _validated(s.EmailConfigWriteSerializer, request)
        services.save_email_configuration(_actor(request), self.organization(), data)
        return self._current()

    @extend_schema(request=s.TestEmailSerializer, responses=s.TestEmailResultSerializer)
    def test(self, request: Request) -> Response:
        data = _validated(s.TestEmailSerializer, request)
        return Response(services.send_test_email(_actor(request), self.organization(), data.get("to", "")))
