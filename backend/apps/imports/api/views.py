"""Thin views of the imports API. Everything needs `imports.job.run`; the services add the master data permission of
the kind of data being imported (organization-wide)."""

from __future__ import annotations

from typing import Any, cast

from django.db.transaction import on_commit
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError
from core.common.idempotency import idempotent
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.context import current_organization
from core.organizations.models import Organization
from core.rbac.api.permissions import RequiresPermission

from .. import selectors, services, tasks
from ..entities import ENTITIES
from ..models import ImportJob
from . import serializers as s

RUN = services.RUN
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _file(content: bytes, name: str) -> HttpResponse:
    response = HttpResponse(content, content_type=XLSX)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


class ImportJobViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    serializer_class = s.ImportJobSerializer
    queryset = ImportJob.objects.none()
    parser_classes = [MultiPartParser]
    filter_fields = ("entity", "status", "mode")
    ordering_fields = ("created_at",)
    http_method_names = ["get", "post", "head", "options"]
    required_permission = {
        "list": RUN, "retrieve": RUN, "create": RUN, "rows": RUN, "commit": RUN, "discard": RUN, "error_file": RUN,
    }  # fmt: skip

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.jobs(organization, _actor(self.request))

    @extend_schema(request={"multipart/form-data": s.ImportUploadSerializer}, responses={201: s.ImportJobSerializer})
    @idempotent
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Upload a file. It is read at once; the check (a dry run) then runs in the background."""
        serializer = s.ImportUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        upload = data["file"]
        job = services.create_job(
            _actor(request),
            self.organization(),
            data["entity"],
            data["mode"],
            upload.name or "import.xlsx",
            upload.read(),
        )
        actor_id = str(_actor(request).pk)
        on_commit(lambda: tasks.validate_job.delay(str(job.pk), actor_id=actor_id))
        return Response(s.ImportJobSerializer(job).data, status=status.HTTP_201_CREATED)

    @extend_schema(parameters=[s.RowQuerySerializer], responses=s.ImportRowSerializer(many=True))
    @action(detail=True, methods=["get"])
    def rows(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        query = s.RowQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        found = selectors.rows(self.get_object(), query.validated_data.get("outcome"))
        page = self.paginate_queryset(cast(Any, found))
        return self.get_paginated_response(s.ImportRowSerializer(page or [], many=True).data)

    @extend_schema(request=None, responses={202: s.ImportJobSerializer})
    @idempotent
    @action(detail=True, methods=["post"])
    def commit(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Import for real. Needs a checked file; ALL_OR_NOTHING also needs a file without errors."""
        job = services.start_commit(_actor(request), self.get_object())
        actor_id = str(_actor(request).pk)
        on_commit(lambda: tasks.commit_job.delay(str(job.pk), actor_id=actor_id))
        return Response(s.ImportJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=None, responses=s.ImportJobSerializer)
    @idempotent
    @action(detail=True, methods=["post"])
    def discard(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(s.ImportJobSerializer(services.discard(_actor(request), self.get_object())).data)

    @extend_schema(responses={200: bytes})
    @action(detail=True, methods=["get"], url_path="error-file")
    def error_file(self, request: Request, *args: Any, **kwargs: Any) -> HttpResponse:
        job = self.get_object()
        return _file(services.error_file(_actor(request), job), f"import-errors-{job.entity.lower()}.xlsx")


class ImportEntitiesView(GenericAPIView):
    """The kinds of data that can be imported, with their columns (for the wizard)."""

    permission_classes = [RequiresPermission]
    required_permission = RUN
    serializer_class = s.EntitySerializer
    pagination_class = None

    @extend_schema(responses=s.EntitySerializer(many=True))
    def get(self, request: Request) -> Response:
        organization = current_organization(request)
        return Response(
            [
                {
                    "key": e.key, "label_en": e.label_en, "label_bn": e.label_bn, "can_export": e.can_export,
                    "columns": [
                        {
                            "key": c.key, "en": c.en, "bn": c.bn, "kind": c.kind, "required": c.required,
                            "example": c.example,
                        }
                        for c in e.columns(organization)
                    ],
                }
                for e in ENTITIES.values()
            ]
        )  # fmt: skip


class _FileView(GenericAPIView):
    permission_classes = [RequiresPermission]
    required_permission = RUN
    serializer_class = s.EntitySerializer
    pagination_class = None

    def entity_key(self) -> str:
        key = str(self.kwargs["entity"]).upper()
        if key not in ENTITIES:
            raise NotFoundError()
        return key


class ImportTemplateView(_FileView):
    @extend_schema(responses={200: bytes})
    def get(self, request: Request, entity: str) -> HttpResponse:
        key = self.entity_key()
        return _file(
            services.template_file(_actor(request), current_organization(request), key), f"{key.lower()}-template.xlsx"
        )


class ImportExportView(_FileView):
    @extend_schema(responses={200: bytes})
    def get(self, request: Request, entity: str) -> HttpResponse:
        key = self.entity_key()
        organization = current_organization(request)
        content = services.export_file(_actor(request), organization, key)
        audit.record(_actor(request), "imports.export.downloaded", organization, {"entity": key}, request,
                     organization=organization)  # fmt: skip
        return _file(content, f"{key.lower()}-export.xlsx")
