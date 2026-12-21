"""Thin views for attachments, plus the public endpoint that redeems a signed download link."""

from __future__ import annotations

from typing import Any, cast

from django.conf import settings
from django.http import FileResponse, HttpResponseBase
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from core.accounts.models import User
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.context import current_organization
from core.rbac.api.permissions import ANY_MEMBER, RequiresPermission

from .. import selectors, services
from ..models import Attachment
from . import serializers as s


def _actor(request: Request) -> User:
    return cast(User, request.user)


class AttachmentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, OrgScopedViewSet):
    """Files attached to one record. Reach follows the owner record (selectors.owner_record)."""

    serializer_class = s.AttachmentSerializer
    queryset = Attachment.objects.none()
    parser_classes = [MultiPartParser]
    filter_backends = []
    required_permission = {
        "list": selectors.VIEW, "retrieve": selectors.VIEW, "download_url": selectors.VIEW, "create": selectors.UPLOAD,
    }  # fmt: skip
    http_method_names = ["get", "post", "head", "options"]

    def get_object(self) -> Attachment:
        return selectors.get_attachment(_actor(self.request), self.organization(), self.kwargs["pk"])

    @extend_schema(parameters=[s.OwnerQuerySerializer], responses=s.AttachmentSerializer(many=True))
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        query = s.OwnerQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        found = selectors.attachments_of(_actor(request), self.organization(), **query.validated_data)
        page = self.paginate_queryset(cast(Any, found))
        return self.get_paginated_response(s.AttachmentSerializer(page or [], many=True).data)

    @extend_schema(
        request={"multipart/form-data": s.AttachmentUploadSerializer}, responses={201: s.AttachmentSerializer}
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = s.AttachmentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        attachment = services.upload(
            _actor(request), self.organization(), data["owner_type"], data["owner_id"], data["file"]
        )
        return Response(s.AttachmentSerializer(attachment).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses=s.DownloadUrlSerializer)
    @action(detail=True, methods=["get"], url_path="download-url")
    def download_url(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        url = services.issue_download_url(_actor(request), self.organization(), self.get_object())
        return Response({"url": url, "expires_in": settings.ATTACHMENT_URL_SECONDS})


class OrganizationLogoViewSet(ViewSet):
    """The active organization's logo. Every member may see it; `orgs.organization.manage` chooses it."""

    permission_classes = [RequiresPermission]
    required_permission = {
        "retrieve": ANY_MEMBER, "update": "orgs.organization.manage", "destroy": "orgs.organization.manage",
    }  # fmt: skip
    http_method_names = ["get", "put", "delete", "head", "options"]

    @extend_schema(responses={(200, "image/*"): OpenApiTypes.BINARY, 204: None})
    def retrieve(self, request: Request) -> HttpResponseBase:
        attachment = selectors.organization_logo(current_organization(request))
        if attachment is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        response = FileResponse(selectors.open_file(attachment), content_type=attachment.content_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(request=s.LogoSerializer, responses={204: None})
    def update(self, request: Request) -> Response:
        serializer = s.LogoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_organization_logo(
            _actor(request), current_organization(request), serializer.validated_data["attachment"]
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def destroy(self, request: Request) -> Response:
        services.set_organization_logo(_actor(request), current_organization(request), None)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AttachmentDownloadView(APIView):
    """Serves the file behind a signed link. Public on purpose: a browser link carries no bearer token. The signature
    is the credential, and `services.redeem` re-checks the issuer's access on every use."""

    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, auth=[])
    def get(self, request: Request, token: str) -> FileResponse:
        attachment = services.redeem(token)
        response = FileResponse(
            selectors.open_file(attachment),
            as_attachment=True,
            filename=attachment.original_name,
            content_type=attachment.content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response
