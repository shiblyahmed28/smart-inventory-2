"""The custody register (9.6). Thin: `services/custody.py`."""

from __future__ import annotations

import uuid
from typing import Any, cast

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts import selectors as accounts
from core.accounts.models import User
from core.common.exceptions import NotFoundError, PermissionDeniedError, ValidationFailed
from core.common.idempotency import idempotent
from core.organizations.api.views import OrgScopedViewSet
from core.rbac import selectors as rbac
from core.rbac.api.permissions import ANY_MEMBER

from .. import selectors
from ..models import CustodyRecord
from ..services import custody
from . import serializers as s

MANAGE = custody.MANAGE


class CustodyViewSet(OrgScopedViewSet):
    serializer_class = s.CustodySerializer
    queryset = CustodyRecord.objects.none()
    filter_fields = ("state", "warehouse", "item", "party")
    search_fields = (
        "item__code",
        "item__name_en",
        "item__name_bn",
        "unit__oid",
        "issued_txn__number",
        "write_offs__number",
    )
    ordering_fields = ("due_date", "received_at")
    required_permission = {
        "list": MANAGE, "retrieve": MANAGE, "transfer": MANAGE, "write_off": MANAGE, "clearance": custody.CLEARANCE,
        "mine": ANY_MEMBER,
    }  # fmt: skip

    def _actor(self) -> User:
        return cast(User, self.request.user)

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return CustodyRecord.objects.none()
        rows = selectors.custody(self._actor(), self.organization())
        if self.request.query_params.get("overdue") == "true":
            rows = rows.filter(state="OPEN", due_date__lt=timezone.localdate())
        return rows.order_by("-id")

    def _page(self, rows: Any) -> Response:
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.CustodySerializer(page, many=True).data)

    def list(self, request: Request) -> Response:
        return self._page(self.filter_queryset(self.get_queryset()))

    def _respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK) -> Response:
        record = selectors.custody(self._actor(), self.organization()).filter(pk=pk).first()
        if record is None:
            raise NotFoundError()
        return Response(s.CustodySerializer(record).data, status=code)

    @extend_schema(responses=s.CustodySerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        return self._respond(pk)

    @extend_schema(responses=s.CustodySerializer(many=True))
    def mine(self, request: Request) -> Response:
        return self._page(selectors.my_custody(self._actor(), self.organization()).order_by("due_date", "id"))

    @extend_schema(
        parameters=[OpenApiParameter("employee", OpenApiTypes.UUID, required=True)], responses=s.ClearanceSerializer
    )
    def clearance(self, request: Request) -> Response:
        """For HR exit (13.2 calls it). A clean answer must cover every warehouse: the whole organization only."""
        organization = self.organization()
        if not rbac.effective_scope(self._actor(), organization, custody.CLEARANCE).everything:
            raise PermissionDeniedError()
        try:
            wanted = uuid.UUID(str(request.query_params.get("employee", "")))
        except ValueError:
            raise ValidationFailed("Name the employee.", message_bn="কর্মী উল্লেখ করুন।") from None
        employee = accounts.employees_of(organization).filter(pk=wanted).first()
        if employee is None:
            raise NotFoundError()
        rows = list(selectors.clearance(organization, employee).order_by("due_date", "id"))
        data = {"employee": employee.pk, "clear": not rows, "items": rows}
        return Response(s.ClearanceSerializer(data).data)

    @extend_schema(request=s.HandOverSerializer, responses={201: s.CustodySerializer})
    @idempotent
    def transfer(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.HandOverSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        new = custody.hand_over(self._actor(), self.organization(), pk, v.get("employee"), v.get("party"), v.get("qty"))
        return self._respond(new.pk, status.HTTP_201_CREATED)

    @extend_schema(request=s.WriteOffInputSerializer, responses={201: s.WriteOffSerializer})
    @idempotent
    def write_off(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.WriteOffInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        wanted = custody.ask_write_off(self._actor(), self.organization(), pk, v["reason"], v.get("qty"))
        return Response(s.WriteOffSerializer(wanted).data, status=status.HTTP_201_CREATED)
