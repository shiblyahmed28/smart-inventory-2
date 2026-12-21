"""Transfers and reservations (6.5). Thin: `services/transfers.py`, `services/reservations.py`, `selectors.py`.

A transfer is read with `inventory.stock.view` of either warehouse; each step needs its own permission in the
warehouse that takes it (anything else is 404)."""

from __future__ import annotations

import uuid
from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.warehouses import selectors as warehouses
from core.common.exceptions import InvalidState, NotFoundError
from core.common.idempotency import idempotent

from .. import selectors
from ..models import StockTransfer
from ..services import reorder, reservations, transfers
from . import serializers_transfers as s
from .views_stock import VIEW, _LedgerViewSet

IF_MATCH = "If-Match"
MANAGE = "inventory.reservation.manage"


def _lines(raw: list[dict[str, Any]]) -> list[transfers.TransferLine]:
    return [
        transfers.TransferLine(
            item_id=x["item"],
            qty=x["qty"],
            from_location_id=x["from_location"],
            uom_id=x.get("uom"),
            lot_id=x.get("lot"),
            unit_id=x.get("unit"),
            pool_id=x.get("pool"),
            grade_id=x.get("grade"),
            remarks=x.get("remarks", ""),
            identification_method=x.get("identification_method", "MANUAL"),
            scanned_values=tuple(x.get("scanned_values", ())),
        )
        for x in raw
    ]


def _parts(raw: list[dict[str, Any]]) -> list[transfers.Part]:
    return [transfers.Part(x["line"], x.get("qty"), x.get("location"), x.get("status", "AVAILABLE")) for x in raw]


class TransferViewSet(_LedgerViewSet):
    serializer_class = s.TransferSerializer
    queryset = StockTransfer.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]
    required_permission = {
        "list": VIEW,
        "retrieve": VIEW,
        "in_transit": VIEW,
        "destinations": transfers.CREATE,
        "create": transfers.CREATE,
        "partial_update": transfers.CREATE,
        "cancel": transfers.CREATE,
        "approve": transfers.APPROVE,
        "resolve_discrepancy": transfers.APPROVE,
        "dispatch_goods": transfers.DISPATCH,
        "receive": transfers.RECEIVE,
    }

    def respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK, warnings: tuple[str, ...] = ()) -> Response:
        transfer = selectors.transfers(self.organization(), None, {}).get(pk=pk)
        context = {**self.get_serializer_context(), "warnings": warnings}
        response = Response(s.TransferDetailSerializer(transfer, context=context).data, status=code)
        response["ETag"] = transfer.etag
        return response

    @extend_schema(parameters=[s.TransferQuerySerializer], responses=s.TransferSerializer(many=True))
    def list(self, request: Request) -> Response:
        filters = self.query(s.TransferQuerySerializer)
        rows = selectors.transfers(self.organization(), self.visible(), filters)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.TransferSerializer(page, many=True).data)

    @extend_schema(responses=s.TransferDetailSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        if not selectors.transfers(self.organization(), self.visible(), {}).filter(pk=pk).exists():
            raise NotFoundError()
        return self.respond(pk)

    @extend_schema(responses=s.DestinationSerializer(many=True))
    def destinations(self, request: Request) -> Response:
        """Where goods can be sent: any active warehouse of the organization, also outside the sender's scope."""
        rows = warehouses.warehouses(self.organization()).filter(is_active=True).order_by("code")
        return Response(s.DestinationSerializer(rows, many=True).data)

    @extend_schema(responses=s.InTransitSerializer(many=True))
    def in_transit(self, request: Request) -> Response:
        rows = selectors.in_transit(self.organization(), self.visible())
        return Response(s.InTransitSerializer(rows, many=True).data)

    @extend_schema(request=s.TransferInputSerializer, responses={201: s.TransferDetailSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        serializer = s.TransferInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        transfer = transfers.create(
            self.user(),
            self.organization(),
            data["source_warehouse"],
            data["destination_warehouse"],
            {n: data[n] for n in transfers.HEADER_FIELDS if n in data},
            _lines(data["lines"]),
        )
        return self.respond(transfer.pk, status.HTTP_201_CREATED)

    @extend_schema(request=s.TransferChangeSerializer, responses=s.TransferDetailSerializer)
    @idempotent
    def partial_update(self, request: Request, pk: uuid.UUID) -> Response:
        data_in: Any = request.data
        serializer = s.TransferChangeSerializer(data=data_in, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lines = None
        if "lines" in data:
            # a partial serializer does not enforce the required fields of its children
            full = s.TransferLineInputSerializer(data=data_in["lines"], many=True)
            full.is_valid(raise_exception=True)
            lines = _lines(full.validated_data)
        transfers.update(
            self.user(),
            self.organization(),
            pk,
            request.headers.get(IF_MATCH),
            {n: data[n] for n in transfers.HEADER_FIELDS if n in data},
            lines,
        )
        return self.respond(pk)

    @extend_schema(request=None, responses=s.TransferDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def approve(self, request: Request, pk: uuid.UUID) -> Response:
        transfers.approve(self.user(), self.organization(), pk)
        return self.respond(pk)

    @extend_schema(request=None, responses=s.TransferDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def cancel(self, request: Request, pk: uuid.UUID) -> Response:
        transfers.cancel(self.user(), self.organization(), pk)
        return self.respond(pk)

    @extend_schema(request=None, responses=s.TransferDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def dispatch_goods(self, request: Request, pk: uuid.UUID) -> Response:
        _, result = transfers.dispatch(self.user(), self.organization(), pk, request.headers["Idempotency-Key"])
        return self.respond(pk, warnings=result.warnings)

    @extend_schema(request=s.ReceiveSerializer, responses=s.TransferDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def receive(self, request: Request, pk: uuid.UUID) -> Response:
        serializer = s.ReceiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _, result = transfers.receive(
            self.user(),
            self.organization(),
            pk,
            _parts(data.get("lines", [])),
            request.headers["Idempotency-Key"],
            data.get("remarks", ""),
        )
        return self.respond(pk, warnings=result.warnings)

    @extend_schema(request=s.ResolveSerializer, responses=s.TransferDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def resolve_discrepancy(self, request: Request, pk: uuid.UUID) -> Response:
        serializer = s.ResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _, result = transfers.resolve_discrepancy(
            self.user(),
            self.organization(),
            pk,
            data["action"],
            _parts(data.get("lines", [])),
            request.headers["Idempotency-Key"],
            data.get("reason_code", ""),
            data.get("remarks", ""),
        )
        return self.respond(pk, warnings=result.warnings)


class ReservationViewSet(_LedgerViewSet):
    serializer_class = s.ReservationSerializer
    queryset = StockTransfer.objects.none()
    http_method_names = ["get", "post", "head", "options"]
    required_permission = {"list": VIEW, "create": MANAGE, "release": MANAGE}

    def _one(self, pk: uuid.UUID, code: int = status.HTTP_200_OK) -> Response:
        row = selectors.reservations(self.organization(), None, {}).get(pk=pk)
        return Response(s.ReservationSerializer(row).data, status=code)

    @extend_schema(parameters=[s.ReservationQuerySerializer], responses=s.ReservationSerializer(many=True))
    def list(self, request: Request) -> Response:
        filters = self.query(s.ReservationQuerySerializer)
        rows = selectors.reservations(self.organization(), self.visible(), filters)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.ReservationSerializer(page, many=True).data)

    @extend_schema(request=s.ReservationInputSerializer, responses={201: s.ReservationSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        serializer = s.ReservationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        organization = self.organization()
        location = warehouses.locations(organization).filter(pk=data["location"]).first()
        allowed = self.visible()  # of the manage permission
        if location is None or (allowed is not None and location.warehouse_id not in allowed):
            raise NotFoundError()
        hold = reservations.Hold(
            location.pk, data["item"], data["qty"], data.get("lot"), data.get("unit"),
            pool_id=data.get("pool"), grade_id=data.get("grade"),
        )  # fmt: skip
        made = reservations.reserve(
            self.user(),
            organization,
            [hold],
            expires_at=data.get("expires_at"),
            remarks=data.get("remarks", ""),
        )
        return self._one(made[0].pk, status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=s.ReservationSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def release(self, request: Request, pk: uuid.UUID) -> Response:
        row = selectors.reservations(self.organization(), self.visible(), {}).filter(pk=pk).first()
        if row is None:
            raise NotFoundError()
        if row.source_doc_type:  # a document's own hold is given back through the document
            raise InvalidState("Release it through its document.", message_bn="নথির মাধ্যমে এই সংরক্ষণ ছাড়ুন।")
        reservations.release(self.user(), self.organization(), pk)
        return self._one(pk)


class ReorderEventViewSet(_LedgerViewSet):
    serializer_class = s.ReorderEventSerializer
    queryset = StockTransfer.objects.none()
    http_method_names = ["get", "post", "head", "options"]
    required_permission = {"list": VIEW, "acknowledge": reorder.ACKNOWLEDGE}

    @extend_schema(parameters=[s.ReorderQuerySerializer], responses=s.ReorderEventSerializer(many=True))
    def list(self, request: Request) -> Response:
        filters = self.query(s.ReorderQuerySerializer)
        rows = selectors.reorder_events(self.organization(), self.visible(), filters)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.ReorderEventSerializer(page, many=True).data)

    @extend_schema(request=None, responses=s.ReorderEventSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def acknowledge(self, request: Request, pk: uuid.UUID) -> Response:
        organization = self.organization()
        if not selectors.reorder_events(organization, self.visible(), {}).filter(pk=pk).exists():
            raise NotFoundError()
        reorder.acknowledge(self.user(), organization, pk)
        row = selectors.reorder_events(organization, None, {}).get(pk=pk)
        return Response(s.ReorderEventSerializer(row).data)
