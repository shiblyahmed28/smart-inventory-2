"""Requisitions and entitlement rules (9.3). Thin: `services/requisitions.py`, `services/entitlements.py`."""

from __future__ import annotations

import uuid
from typing import Any, cast

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.common.idempotency import idempotent
from core.organizations.api.views import OrgScopedViewSet
from core.rbac import selectors as rbac

from .. import note, selectors
from ..models import CollectionSlot, EntitlementRule, Requisition
from ..services import entitlements, fulfilment, requisitions
from . import serializers as s

VIEW = "workflow.requisition.view"
CREATE = requisitions.CREATE
ISSUE = fulfilment.ISSUE
HEADER = ("priority", "required_by", "purpose", "remarks", "org_unit", "warehouse")


def _lines(rows: Any) -> list[requisitions.AskedLine]:
    return [requisitions.AskedLine(x["item"], x["qty"], x.get("uom"), x.get("purpose", "")) for x in rows]


class RequisitionViewSet(OrgScopedViewSet):
    serializer_class = s.RequisitionSerializer
    queryset = Requisition.objects.none()
    filter_fields = ("state", "warehouse", "priority")
    search_fields = ("number", "purpose")
    ordering_fields = ("number", "required_by", "created_at")
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "create": CREATE, "partial_update": CREATE, "submit": CREATE, "cancel": CREATE,
        "stores": VIEW, "quantities": "workflow.requisition.approve",
        "issue": ISSUE, "reserve": ISSUE, "handover_code": ISSUE, "handover": VIEW, "slot": VIEW, "note": VIEW,
    }  # fmt: skip

    def _actor(self) -> User:
        return cast(User, self.request.user)

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return Requisition.objects.none()
        rows = selectors.requisitions(self._actor(), self.organization())
        if self.request.query_params.get("mine") == "true":
            rows = rows.filter(requester=self._actor())
        if self.request.query_params.get("queue") == "true":  # what the reader's stores still have to hand over
            scope = rbac.effective_scope(self._actor(), self.organization(), ISSUE)
            rows = rows.filter(state__in=fulfilment.OPEN)
            if not scope.everything:
                rows = rows.filter(warehouse_id__in=scope.warehouse_ids)
        return rows.order_by("-id")

    def _respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK) -> Response:
        requisition = selectors.requisitions(self._actor(), self.organization()).filter(pk=pk).first()
        if requisition is None:
            raise NotFoundError()
        data = s.RequisitionDetailSerializer(requisition, context=self.get_serializer_context()).data
        response = Response(data, status=code)
        response["ETag"] = requisition.etag
        return response

    def list(self, request: Request) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(s.RequisitionSerializer(page, many=True).data)

    @extend_schema(responses=s.RequisitionDetailSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        return self._respond(pk)

    @extend_schema(request=s.RequisitionInputSerializer, responses={201: s.RequisitionDetailSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        data = s.RequisitionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        requisition = requisitions.create(
            self._actor(), self.organization(), values["warehouse"],
            {k: values[k] for k in HEADER if k in values and k != "warehouse"}, _lines(values["lines"]),
        )  # fmt: skip
        return self._respond(requisition.pk, status.HTTP_201_CREATED)

    @extend_schema(request=s.RequisitionInputSerializer, responses=s.RequisitionDetailSerializer)
    @idempotent
    def partial_update(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.RequisitionInputSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        lines = None
        if "lines" in request.data:
            rows = s.RequisitionLineInputSerializer(data=cast(Any, request.data)["lines"], many=True)
            rows.is_valid(raise_exception=True)
            lines = _lines(rows.validated_data)
        requisitions.update(
            self._actor(), self.organization(), pk, request.headers.get("If-Match"),
            {k: values[k] for k in HEADER if k in values}, lines,
        )  # fmt: skip
        return self._respond(pk)

    @extend_schema(request=None, responses=s.RequisitionDetailSerializer)
    @idempotent
    def submit(self, request: Request, pk: uuid.UUID) -> Response:
        requisitions.submit(self._actor(), self.organization(), pk, request.headers.get("If-Match"))
        return self._respond(pk)

    @extend_schema(request=None, responses=s.RequisitionDetailSerializer)
    @idempotent
    def cancel(self, request: Request, pk: uuid.UUID) -> Response:
        requisitions.cancel(self._actor(), self.organization(), pk, request.headers.get("If-Match"))
        return self._respond(pk)

    @extend_schema(responses=s.StoreSerializer(many=True))
    def stores(self, request: Request) -> Response:
        return Response(s.StoreSerializer(selectors.stores(self.organization()), many=True).data)

    @extend_schema(request=s.QuantitiesSerializer, responses=s.RequisitionDetailSerializer)
    @idempotent
    def quantities(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.QuantitiesSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        wanted = {x["line"]: x["qty"] for x in data.validated_data["lines"]}
        requisitions.set_approved(self._actor(), self.organization(), pk, wanted)
        return self._respond(pk)

    @extend_schema(request=s.IssueInputSerializer, responses=s.RequisitionDetailSerializer)
    @idempotent
    def issue(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.IssueInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        picks = [
            fulfilment.Pick(
                x["line"], x["location"], x["qty"], x.get("lot"), x.get("unit"),
                x.get("identification_method", "MANUAL"), tuple(x.get("scanned_values", ())),
                pool_id=x.get("pool"), grade_id=x.get("grade"),
            )
            for x in data.validated_data.get("picks", ())
        ]  # fmt: skip
        key = request.headers["Idempotency-Key"]
        fulfilment.issue(self._actor(), self.organization(), pk, picks or None, key)
        return self._respond(pk)

    @extend_schema(request=None, responses=s.RequisitionDetailSerializer)
    @idempotent
    def reserve(self, request: Request, pk: uuid.UUID) -> Response:
        fulfilment.hold_again(self._actor(), self.organization(), pk)
        return self._respond(pk)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @idempotent
    def handover_code(self, request: Request, pk: uuid.UUID) -> Response:
        until = fulfilment.send_code(self._actor(), self.organization(), pk)
        return Response({"sent": True, "expires_at": until.isoformat()})

    @extend_schema(request=s.HandoverInputSerializer, responses=s.RequisitionDetailSerializer)
    @idempotent
    def handover(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.HandoverInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        fulfilment.confirm_handover(
            self._actor(), self.organization(), pk, values.get("code", ""), values.get("attachment")
        )
        return self._respond(pk)

    @extend_schema(request=s.SlotChoiceSerializer, responses=s.RequisitionDetailSerializer)
    @idempotent
    def slot(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.SlotChoiceSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        fulfilment.choose_slot(self._actor(), self.organization(), pk, data.validated_data["slot"])
        return self._respond(pk)

    @extend_schema(
        parameters=[OpenApiParameter("output", str, enum=["pdf", "html"])],
        responses={(200, "application/pdf"): OpenApiTypes.BINARY},
    )
    def note(self, request: Request, pk: uuid.UUID) -> HttpResponse:
        requisition = selectors.requisitions(self._actor(), self.organization()).filter(pk=pk).first()
        if requisition is None:
            raise NotFoundError()
        if request.query_params.get("output") == "html":
            return HttpResponse(note.html(requisition), content_type="text/html; charset=utf-8")
        response = HttpResponse(note.pdf(requisition), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{requisition.number.replace("/", "-")}.pdf"'
        return response


class CollectionSlotViewSet(OrgScopedViewSet):
    serializer_class = s.SlotSerializer
    queryset = CollectionSlot.objects.none()
    filter_fields = ("warehouse",)
    required_permission = {"list": VIEW, "create": ISSUE, "destroy": ISSUE}

    def _actor(self) -> User:
        return cast(User, self.request.user)

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return CollectionSlot.objects.none()
        return selectors.collection_slots(self._actor(), self.organization())

    def list(self, request: Request) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(s.SlotSerializer(page, many=True).data)

    @extend_schema(request=s.SlotInputSerializer, responses={201: s.SlotSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        data = s.SlotInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        slot = fulfilment.create_slot(
            self._actor(), self.organization(), values["warehouse"], values["starts_at"], values["ends_at"],
            values.get("capacity", 1), values.get("note", ""),
        )  # fmt: skip
        return Response(s.SlotSerializer(slot).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=s.SlotSerializer)
    @idempotent
    def destroy(self, request: Request, pk: uuid.UUID) -> Response:
        return Response(s.SlotSerializer(fulfilment.remove_slot(self._actor(), self.organization(), pk)).data)


class EntitlementViewSet(OrgScopedViewSet):
    serializer_class = s.EntitlementSerializer
    queryset = EntitlementRule.objects.none()
    filter_fields = ("who_type", "mode", "is_active", "item", "category")
    search_fields = ("designation", "item__code", "item__name_en", "category__name_en")
    ordering_fields = ("who_type", "period", "qty")
    required_permission = {
        "list": entitlements.MANAGE, "retrieve": entitlements.MANAGE, "create": entitlements.MANAGE,
        "partial_update": entitlements.MANAGE, "destroy": entitlements.MANAGE, "reactivate": entitlements.MANAGE,
    }  # fmt: skip

    def _actor(self) -> User:
        return cast(User, self.request.user)

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return EntitlementRule.objects.none()
        organization = self.organization()
        entitlements.ensure_may_manage(self._actor(), organization)
        return selectors.entitlement_rules(organization)

    def _respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK) -> Response:
        rule = self.get_queryset().filter(pk=pk).first()
        if rule is None:
            raise NotFoundError()
        return Response(s.EntitlementSerializer(rule).data, status=code)

    def list(self, request: Request) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(s.EntitlementSerializer(page, many=True).data)

    @extend_schema(responses=s.EntitlementSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        return self._respond(pk)

    @extend_schema(request=s.EntitlementInputSerializer, responses={201: s.EntitlementSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        data = s.EntitlementInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        rule = entitlements.create_rule(self._actor(), self.organization(), data.validated_data)
        return self._respond(rule.pk, status.HTTP_201_CREATED)

    @extend_schema(request=s.EntitlementInputSerializer, responses=s.EntitlementSerializer)
    @idempotent
    def partial_update(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.EntitlementInputSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        entitlements.update_rule(self._actor(), self.organization(), pk, data.validated_data)
        return self._respond(pk)

    @extend_schema(request=None, responses=s.EntitlementSerializer)
    @idempotent
    def destroy(self, request: Request, pk: uuid.UUID) -> Response:
        entitlements.set_active(self._actor(), self.organization(), pk, False)
        return self._respond(pk)

    @extend_schema(request=None, responses=s.EntitlementSerializer)
    @idempotent
    def reactivate(self, request: Request, pk: uuid.UUID) -> Response:
        entitlements.set_active(self._actor(), self.organization(), pk, True)
        return self._respond(pk)
