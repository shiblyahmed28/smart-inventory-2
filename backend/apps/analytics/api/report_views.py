"""Reports over HTTP (8.3). Thin: the access rules are `report_access.py`, the work is `services/`."""

from __future__ import annotations

import uuid
from typing import Any

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.organizations.api.views import OrgScopedViewSet

from .. import selectors
from ..models import ExportFormat, ReportAction
from ..report_access import EXPORT, USE, Access
from ..reports.registry import ordered
from ..services import report_admin
from ..services import reports as engine
from . import serializers as s

PAGE_SIZE, MAX_PAGE_SIZE = 50, 200


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)  # RequiresPermission lets nobody else through
    return request.user


def _number(request: Request, name: str, default: int, ceiling: int) -> int:
    given = request.query_params.get(name)
    if given is None:
        return default
    if not given.isdigit() or not 1 <= int(given) <= ceiling:
        raise engine.invalid(name, f"{name} is a whole number from 1 to {ceiling}.", "সংখ্যাটি সঠিক নয়।")
    return int(given)


def _file(content: bytes, fmt: str, name: str) -> HttpResponse:
    response = HttpResponse(content, content_type=engine.CONTENT_TYPES[ExportFormat(fmt)])
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    return response


class ReportViewSet(OrgScopedViewSet):
    required_permission = {"list": USE, "data": USE, "export": EXPORT}
    serializer_class = s.ReportRequestSerializer

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        organization = self.organization()
        access = Access(_actor(request), organization)
        shown = []
        for definition in ordered():
            if not access.may(definition, ReportAction.VIEW):
                continue
            reach = access.warehouses_for(definition, ReportAction.VIEW)
            options = warehouses.warehouses(organization).filter(pk__in=reach).order_by("code")
            shown.append(
                {
                    "code": definition.code,
                    "name_en": definition.en,
                    "name_bn": definition.bn,
                    "supports_combined": definition.supports_combined,
                    "warehouse_based": definition.warehouse_based,
                    "formats": [f for f in ("pdf", "xlsx", "csv") if access.may(definition, f"export_{f}")],
                    "columns": [
                        {
                            "key": c.key, "name_en": c.en, "name_bn": c.bn, "type": c.type, "default": c.default,
                            "per_warehouse": c.per_warehouse,
                        }
                        for c in engine.offered(access, definition, reach)
                    ],
                    "filters": [
                        {
                            "key": f.key, "name_en": f.en, "name_bn": f.bn, "type": f.type, "required": f.required,
                            "choices": [{"value": v, "name_en": en, "name_bn": bn} for v, en, bn in f.choices],
                        }
                        for f in definition.filters
                    ],
                    "warehouses": [
                        {"id": str(w.pk), "code": w.code, "name_en": w.name_en, "name_bn": w.name_bn} for w in options
                    ],
                }
            )  # fmt: skip
        return Response({"results": shown})

    @extend_schema(
        request=s.ReportRequestSerializer,
        parameters=[OpenApiParameter("page", int), OpenApiParameter("page_size", int)],
        responses=OpenApiTypes.OBJECT,
    )
    def data(self, request: Request, code: str) -> Response:
        """One page of the report as JSON. A POST because the choice is a document, not an address."""
        checked = s.ReportRequestSerializer(data=request.data)
        checked.is_valid(raise_exception=True)
        access = Access(_actor(request), self.organization())
        prepared = engine.prepare(access, code, checked.validated_data)
        page = _number(request, "page", 1, 1_000_000)
        size = _number(request, "page_size", PAGE_SIZE, MAX_PAGE_SIZE)
        rows = prepared.definition.rows(prepared.query)
        count, totals = selectors.report_summary(rows, prepared.columns)
        shown = []
        for row in rows[(page - 1) * size : page * size]:
            line = {c.key: _json(c.value(row, "en"), c.type) for c in prepared.columns if not c.bilingual}
            for c in prepared.columns:
                if c.bilingual:
                    line[f"{c.key}_en"] = c.value(row, "en") or ""
                    line[f"{c.key}_bn"] = c.value(row, "bn") or ""
            if "warehouse_key" in row:
                line["warehouse_id"] = str(row["warehouse_key"])
            shown.append(line)
        return Response(
            {
                "columns": [c.key for c in prepared.columns],
                "mode": "combined" if prepared.query.combined else "separate",
                "count": count,
                "page": page,
                "page_size": size,
                "results": shown,
                "totals": {c.key: _json(totals[c.key], c.type) for c in prepared.columns if c.key in totals},
            }
        )

    @extend_schema(request=s.ReportExportSerializer, responses={200: OpenApiTypes.BINARY, 202: OpenApiTypes.OBJECT})
    def export(self, request: Request, code: str) -> HttpResponse | Response:
        checked = s.ReportExportSerializer(data=request.data)
        checked.is_valid(raise_exception=True)
        given = dict(checked.validated_data)
        fmt, language = given.pop("format"), given.pop("language")
        made = engine.export(_actor(request), self.organization(), code, given, fmt, language)
        if made.content is None:
            return Response({"execution": s.ReportExecutionSerializer(made.execution).data}, status=202)
        return _file(made.content, fmt, made.execution.file_name)


def _json(value: Any, kind: str) -> Any:
    if value is None:
        return None
    if kind in ("quantity", "money"):
        return engine.render.plain(value, kind)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


class ReportExecutionViewSet(OrgScopedViewSet):
    """A person's own exports."""

    required_permission = {"list": USE, "retrieve": USE, "download_url": EXPORT}
    serializer_class = s.ReportExecutionSerializer

    def scoped_queryset(self, organization: Any) -> Any:
        return selectors.executions(organization, _actor(self.request))

    def get_queryset(self) -> Any:
        # warehouse scope is checked again when a file is asked for; the history is only ever the caller's own
        return self.scoped_queryset(self.organization())

    def _own(self, pk: uuid.UUID) -> Any:
        found = self.get_queryset().filter(pk=pk).first()
        if found is None:
            raise NotFoundError()
        return found

    @extend_schema(responses=s.ReportExecutionSerializer(many=True))
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response({"results": s.ReportExecutionSerializer(self.get_queryset()[:100], many=True).data})

    @extend_schema(responses=s.ReportExecutionSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        return Response(s.ReportExecutionSerializer(self._own(pk)).data)

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def download_url(self, request: Request, pk: uuid.UUID) -> Response:
        return Response({"url": engine.issue_download_url(_actor(request), self._own(pk))})


class ReportDownloadView(APIView):
    """The signed link is the credential: it lasts minutes and is checked against what its owner may see now."""

    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request: Request, token: str) -> HttpResponse:
        execution, content = engine.redeem(token)
        return _file(content, execution.format, execution.file_name)


class SavedReportViewSet(OrgScopedViewSet):
    required_permission = USE
    serializer_class = s.SavedReportSerializer

    @extend_schema(responses=s.SavedReportOutputSerializer(many=True))
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        rows = selectors.saved_reports(self.organization(), _actor(request))
        return Response({"results": s.SavedReportOutputSerializer(rows, many=True).data})

    @extend_schema(responses={201: s.SavedReportOutputSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        checked = s.SavedReportSerializer(data=request.data)
        checked.is_valid(raise_exception=True)
        saved = report_admin.save_report(_actor(request), self.organization(), checked.validated_data)
        return Response(s.SavedReportOutputSerializer(saved).data, status=201)

    @extend_schema(request=None, responses={204: None})
    def destroy(self, request: Request, pk: uuid.UUID) -> Response:
        report_admin.delete_saved_report(_actor(request), self.organization(), pk)
        return Response(status=204)


class ReportAccessViewSet(OrgScopedViewSet):
    required_permission = report_admin.MANAGE
    serializer_class = s.ReportAccessSerializer

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request: Request, code: str) -> Response:
        report_admin.ensure_may_manage(_actor(request), self.organization())
        return Response({"results": report_admin.access_matrix(self.organization(), code)})

    @extend_schema(responses={204: None})
    def partial_update(self, request: Request, code: str) -> Response:
        checked = s.ReportAccessSerializer(data=request.data)
        checked.is_valid(raise_exception=True)
        report_admin.set_access(
            _actor(request), self.organization(), code, checked.validated_data["role"],
            checked.validated_data["actions"],
        )  # fmt: skip
        return Response(status=204)
