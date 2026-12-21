"""Label templates, printing and the print history (7.1). Thin: the rules are in `services/`."""

from __future__ import annotations

import uuid
from typing import Any

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.common.exceptions import NotFoundError, PermissionDeniedError
from core.common.idempotency import idempotent
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from .. import selectors
from ..adapters.pdf import html
from ..models import Direction, IdentificationPolicy, LabelPrintJob, LabelTemplate, ScanSession
from ..services import policies, printing, scanning, sessions, templates
from . import serializers as s

PRINT = "identification.label.print"
MANAGE = "identification.template.manage"
POLICY = "identification.policy.manage"


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)  # RequiresPermission lets nobody else through
    return request.user


def _preview_data(body: Any) -> dict[str, Any]:
    typed = dict(body.items()) if isinstance(body, dict) else {}
    return {"code": "PREVIEW", "name_en": "Preview"} | typed


class OrganizationWideMixin(OrgScopedViewSet):
    """Templates are shared by every warehouse: changing them needs the permission organization-wide."""

    organization_wide = MANAGE

    def ensure_everything(self) -> None:
        scope = effective_scope(_actor(self.request), self.organization(), self.organization_wide)
        if not scope.everything:
            raise PermissionDeniedError(
                "This needs the permission for the whole organization.",
                message_bn="এর জন্য পুরো প্রতিষ্ঠানের অনুমতি প্রয়োজন।",
                code="scope_too_narrow",
            )


class TemplateViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, OrganizationWideMixin):
    serializer_class = s.TemplateSerializer
    queryset = LabelTemplate.objects.none()
    required_permission = {"list": PRINT, "retrieve": PRINT, "create": MANAGE, "partial_update": MANAGE}
    filter_fields = ("code", "is_active")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en")

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.templates(organization)

    def apply_scope(self, queryset: Any) -> Any:
        return queryset  # organization-wide: no warehouse narrows them

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        self.ensure_everything()
        serializer = s.TemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        template = templates.create(_actor(request), self.organization(), dict(serializer.validated_data))
        return Response(
            s.TemplateSerializer(template).data, status=status.HTTP_201_CREATED, headers={"ETag": template.etag}
        )

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        template = self.get_object()
        return Response(s.TemplateSerializer(template).data, headers={"ETag": template.etag})

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        self.ensure_everything()
        template = self.get_object()
        serializer = s.TemplateSerializer(template, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        saved = templates.update(_actor(request), template, data, request.headers.get("If-Match"))
        return Response(s.TemplateSerializer(saved).data, headers={"ETag": saved.etag})


class LabelViewSet(OrgScopedViewSet):
    queryset = LabelPrintJob.objects.none()
    required_permission = {"print_labels": PRINT, "preview": PRINT}

    def apply_scope(self, queryset: Any) -> Any:
        return queryset

    @extend_schema(request=s.PrintSerializer, responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def print_labels(self, request: Request, *args: Any, **kwargs: Any) -> HttpResponse:
        serializer = s.PrintSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        template = selectors.templates(self.organization()).filter(pk=data["template"]).first()
        if template is None:
            raise NotFoundError()
        targets = [printing.Target(x["type"], x["id"]) for x in data["targets"]]
        rendered, _ = printing.print_labels(
            _actor(request), self.organization(), template, targets, data["format"], data["copies"]
        )
        response = HttpResponse(rendered.content, content_type=rendered.content_type)
        response["Content-Disposition"] = f'attachment; filename="{rendered.filename}"'
        return response

    @extend_schema(request=s.TemplateSerializer, responses=s.PreviewSerializer)
    def preview(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """A template as typed, on a sample record. Nothing is saved."""
        serializer = s.TemplateSerializer(data=_preview_data(request.data))
        serializer.is_valid(raise_exception=True)
        template = templates.check(
            LabelTemplate(organization=self.organization(), **dict(serializer.validated_data))
        )  # fmt: skip
        count = template.columns * template.rows
        # a label is shown about 400 px wide, a whole A4 sheet smaller than the paper
        zoom = 0.6 if count > 1 else min(3.0, 105 / float(template.width_mm))
        return Response({"html": html(template, [printing.SAMPLE] * count, zoom=zoom)})


class JobViewSet(mixins.ListModelMixin, OrgScopedViewSet):
    """One's own print history; whoever manages the templates for the organization sees everybody's."""

    serializer_class = s.JobSerializer
    queryset = LabelPrintJob.objects.none()
    required_permission = {"list": PRINT}
    ordering_fields = ("created_at",)

    def scoped_queryset(self, organization: Organization) -> Any:
        actor = _actor(self.request)
        everything = effective_scope(actor, organization, MANAGE).everything
        return selectors.print_jobs(organization, None if everything else actor.pk)

    def apply_scope(self, queryset: Any) -> Any:
        return queryset


class ScanViewSet(OrgScopedViewSet):
    """A POST although it only reads: a scanned value does not belong in a URL or an access log."""

    queryset = LabelPrintJob.objects.none()
    required_permission = {"resolve": scanning.VIEW}

    def apply_scope(self, queryset: Any) -> Any:
        return queryset

    @extend_schema(request=s.ScanSerializer, responses=s.FoundSerializer)
    def resolve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = s.ScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        found = scanning.resolve(_actor(request), self.organization(), serializer.validated_data["value"])
        return Response(s.FoundSerializer(found).data)


class PolicyViewSet(mixins.ListModelMixin, OrganizationWideMixin):
    """Policies are about the whole organization, so changing them needs the permission organization-wide."""

    organization_wide = POLICY
    serializer_class = s.PolicySerializer
    queryset = IdentificationPolicy.objects.none()
    required_permission = {"list": POLICY, "create": POLICY, "destroy": POLICY}
    filter_fields = ("technology", "level", "value")

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.policies(organization)

    def apply_scope(self, queryset: Any) -> Any:
        return queryset

    def get_serializer_context(self) -> dict[str, Any]:
        context = dict(super().get_serializer_context())
        if not getattr(self, "swagger_fake_view", False):
            context["labels"] = policies.target_labels(self.organization())
        return context

    @extend_schema(request=s.PolicySetSerializer, responses=s.PolicySerializer)
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        self.ensure_everything()
        serializer = s.PolicySetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = policies.set_policy(_actor(request), self.organization(), **serializer.validated_data)
        return Response(self.get_serializer(row).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        self.ensure_everything()
        policies.remove(_actor(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class _SessionViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    """Mass stock in or out: the caller's own sessions."""

    direction = ""
    queryset = ScanSession.objects.none()
    filter_fields = ("state",)

    def get_serializer_class(self) -> Any:
        return s.SessionDetailSerializer if self.action == "retrieve" else s.SessionSerializer

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.sessions_of(organization, _actor(self.request), self.direction)

    def apply_scope(self, queryset: Any) -> Any:
        if self.action == "list":
            queryset = selectors.without_expired(queryset)
        scope = effective_scope(
            _actor(self.request), self.organization(), sessions.PERMISSIONS[Direction(self.direction)][0]
        )
        return queryset if scope.everything else queryset.filter(warehouse_id__in=scope.warehouse_ids)

    def _detail(self) -> Any:
        return s.SessionDetailSerializer(self.get_object()).data

    def _body(self, serializer_class: Any) -> dict[str, Any]:
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    @extend_schema(request=s.SessionStartSerializer, responses=s.SessionDetailSerializer)
    @idempotent
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = self._body(s.SessionStartSerializer)
        warehouse = data.pop("warehouse")
        session = sessions.start(_actor(request), self.organization(), self.direction, warehouse, data)
        return Response(s.SessionDetailSerializer(session).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.SessionChangeSerializer, responses=s.SessionDetailSerializer)
    @idempotent
    def partial_update(self, request: Request, pk: uuid.UUID) -> Response:
        data = self._body(s.SessionChangeSerializer)
        sessions.update(_actor(request), self.organization(), self.direction, pk, data)
        return Response(self._detail())

    @idempotent
    def destroy(self, request: Request, pk: uuid.UUID) -> Response:
        sessions.discard(_actor(request), self.organization(), self.direction, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=None, responses=s.SessionDetailSerializer)
    @idempotent
    def remove_line(self, request: Request, pk: uuid.UUID, line_id: uuid.UUID) -> Response:
        sessions.remove_row(_actor(request), self.organization(), self.direction, pk, line_id)
        return Response(self._detail())

    @extend_schema(request=s.SessionPostSerializer, responses=s.SessionDetailSerializer)
    @idempotent
    def post_session(self, request: Request, pk: uuid.UUID) -> Response:
        data = self._body(s.SessionPostSerializer)
        sessions.post(
            _actor(request),
            self.organization(),
            self.direction,
            pk,
            request.headers["Idempotency-Key"],
            exclude_invalid=data["exclude_invalid"],
        )
        return Response(self._detail())

    def _answer(self, line: Any, duplicate: bool) -> Response:
        return Response({"line": str(line.pk), "duplicate": duplicate, "session": self._detail()})


def _session_permissions(code: str) -> dict[str, str]:
    actions = ("list", "retrieve", "create", "partial_update", "destroy", "remove_line", "post_session")
    return dict.fromkeys((*actions, "scan", "change_line"), code)


class MassStockInViewSet(_SessionViewSet):
    direction = Direction.IN
    required_permission = _session_permissions("inventory.mass_stock_in.post")

    @extend_schema(request=s.ScanInSerializer, responses=s.ScanAnswerSerializer)
    @idempotent
    def scan(self, request: Request, pk: uuid.UUID) -> Response:
        data = self._body(s.ScanInSerializer)
        given = {k: data.pop(k) for k in ("value", "method", "count") if k in data}
        line, duplicate = sessions.add_rows(_actor(request), self.organization(), pk, fields=data, **given)
        return self._answer(line, duplicate)

    @extend_schema(request=s.RowFieldsSerializer, responses=s.SessionDetailSerializer)
    @idempotent
    def change_line(self, request: Request, pk: uuid.UUID, line_id: uuid.UUID) -> Response:
        data = self._body(s.RowFieldsSerializer)
        sessions.change_row(_actor(request), self.organization(), pk, line_id, data)
        return Response(self._detail())


class MassStockOutViewSet(_SessionViewSet):
    direction = Direction.OUT
    required_permission = _session_permissions("inventory.mass_stock_out.post")

    @extend_schema(request=s.ScanOutSerializer, responses=s.ScanAnswerSerializer)
    @idempotent
    def scan(self, request: Request, pk: uuid.UUID) -> Response:
        data = self._body(s.ScanOutSerializer)
        line, duplicate = sessions.scan_out(_actor(request), self.organization(), pk, data["value"], data["method"])
        return self._answer(line, duplicate)
