"""The stock document endpoints: stock in and out (6.2), returns, adjustments and status changes (6.3). Thin: the
documents are in `services/documents/`, reads in `selectors.py`.

Reading needs `inventory.stock.view`, writing the kind's own permission, both inside the caller's warehouses
(anything else is 404). A posted document is corrected by reversing its transaction (`/transactions/{id}/reverse/`)."""

from __future__ import annotations

import uuid
from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from core.common.exceptions import NotFoundError
from core.common.idempotency import idempotent

from .. import selectors
from ..models import DocumentState, StockDocument
from ..services.documents import adjustment, drafts, pool_move, returns, status_change, stock_in, stock_out
from . import serializers_documents as s
from .views_stock import VIEW, _LedgerViewSet

IF_MATCH = "If-Match"


def _lines(raw: list[dict[str, Any]]) -> list[drafts.DocumentLine]:
    return [
        drafts.DocumentLine(
            item_id=x["item"],
            qty=x["qty"],
            uom_id=x.get("uom"),
            location_id=x.get("location"),
            status_id=x.get("status"),
            to_status_id=x.get("to_status"),
            pool_id=x.get("pool"),
            grade_id=x.get("grade"),
            to_pool_id=x.get("to_pool"),
            to_grade_id=x.get("to_grade"),
            direction=x.get("direction", ""),
            lot_id=x.get("lot"),
            lot_no=x.get("lot_no", ""),
            mfg_date=x.get("mfg_date"),
            expiry_date=x.get("expiry_date"),
            unit_id=x.get("unit"),
            serial_no=x.get("serial_no", ""),
            unit_cost=x.get("unit_cost"),
            remarks=x.get("remarks", ""),
            identification_method=x.get("identification_method", "MANUAL"),
            scanned_values=tuple(x.get("scanned_values", ())),
        )
        for x in raw
    ]


def _header(data: dict[str, Any]) -> dict[str, Any]:
    header: dict[str, Any] = {
        str(n): data[n] for n in ("reason_code", "reference_no", "purpose", "remarks") if n in data
    }
    for name in ("supplier", "counterparty"):
        if name in data:
            header[f"{name}_id"] = data[name]
    return header


class _DocumentViewSet(_LedgerViewSet):
    serializer_class = s.DocumentListSerializer
    queryset = StockDocument.objects.none()
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    kind: drafts.Kind

    def detail_of(self, document: StockDocument, warnings: tuple[str, ...] = ()) -> dict[str, Any]:
        may_post = self.warehouses_of(self.kind.permission)
        context = self.with_values()
        allowed = context["value_warehouses"]
        sees_value = allowed is None or document.warehouse_id in allowed
        context["sees_cost"] = sees_value or (
            document.state == DocumentState.DRAFT and (may_post is None or document.warehouse_id in may_post)
        )
        context["hints"] = document.state == DocumentState.DRAFT
        context["waiting"] = (
            {x.line.pk: x.left for x in selectors.return_waiting(document)} if self.kind is returns.KIND else {}
        )
        context["warnings"] = warnings
        return dict(s.DocumentDetailSerializer(document, context=context).data)

    def respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK, warnings: tuple[str, ...] = ()) -> Response:
        """The document as it is now, with its `ETag`."""
        document = selectors.documents(self.organization(), self.kind.code, None, {}).get(pk=pk)
        response = Response(self.detail_of(document, warnings), status=code)
        response["ETag"] = document.etag
        return response

    @extend_schema(parameters=[s.DocumentQuerySerializer], responses=s.DocumentListSerializer(many=True))
    def list(self, request: Request) -> Response:
        filters = self.query(s.DocumentQuerySerializer)
        rows = selectors.documents(self.organization(), self.kind.code, self.visible(), filters)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.DocumentListSerializer(page, many=True, context=self.with_values()).data)

    @extend_schema(responses=s.DocumentDetailSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        rows = selectors.documents(self.organization(), self.kind.code, self.visible(), {})
        if not rows.filter(pk=pk).exists():
            raise NotFoundError()
        return self.respond(pk)

    @extend_schema(request=s.DocumentSerializerIn, responses={201: s.DocumentDetailSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        serializer = s.DocumentSerializerIn(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        document = drafts.create(
            self.kind, self.user(), self.organization(), data["warehouse"], _header(data), _lines(data["lines"])
        )
        return self.respond(document.pk, status.HTTP_201_CREATED)

    @extend_schema(request=s.DocumentChangeSerializer, responses=s.DocumentDetailSerializer)
    @idempotent
    def partial_update(self, request: Request, pk: uuid.UUID) -> Response:
        data_in: Any = request.data
        serializer = s.DocumentChangeSerializer(data=data_in, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lines = None
        if "lines" in data:
            # a partial serializer does not enforce the required fields of its children
            full = s.DocumentLineInputSerializer(data=data_in["lines"], many=True)
            full.is_valid(raise_exception=True)
            lines = _lines(full.validated_data)
        drafts.update(
            self.kind, self.user(), self.organization(), pk, request.headers.get(IF_MATCH), _header(data), lines
        )
        return self.respond(pk)

    @extend_schema(request=None, responses=s.DocumentDetailSerializer)
    @idempotent
    def destroy(self, request: Request, pk: uuid.UUID) -> Response:
        drafts.cancel(self.kind, self.user(), self.organization(), pk, request.headers.get(IF_MATCH))
        return self.respond(pk)

    @extend_schema(request=None, responses=s.DocumentDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def post_document(self, request: Request, pk: uuid.UUID) -> Response:
        _, result = drafts.post(
            self.kind,
            self.user(),
            self.organization(),
            pk,
            request.headers.get(IF_MATCH),
            request.headers["Idempotency-Key"],
        )
        return self.respond(pk, warnings=result.warnings if result else ("approval_pending",))


def _permissions(kind: drafts.Kind) -> dict[str, str]:
    return {
        "list": VIEW,
        "retrieve": VIEW,
        "create": kind.permission,
        "partial_update": kind.permission,
        "destroy": kind.permission,
        "post_document": kind.permission,
    }


class StockInViewSet(_DocumentViewSet):
    kind = stock_in.KIND
    required_permission = _permissions(stock_in.KIND)


class StockOutViewSet(_DocumentViewSet):
    kind = stock_out.KIND
    required_permission = _permissions(stock_out.KIND)


class ReturnViewSet(_DocumentViewSet):
    kind = returns.KIND
    required_permission = {**_permissions(returns.KIND), "inspect": returns.KIND.permission}

    @extend_schema(request=s.InspectionSerializer, responses=s.DocumentDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def inspect(self, request: Request, pk: uuid.UUID) -> Response:
        serializer = s.InspectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lines = [returns.Inspection(x["line"], x["decision"], x.get("qty")) for x in data["lines"]]
        result = returns.inspect(
            self.user(),
            self.organization(),
            pk,
            lines,
            request.headers["Idempotency-Key"],
            data.get("remarks", ""),
        )
        return self.respond(pk, warnings=result.warnings)


class AdjustmentViewSet(_DocumentViewSet):
    kind = adjustment.KIND
    required_permission = _permissions(adjustment.KIND)


class StatusChangeViewSet(_DocumentViewSet):
    kind = status_change.KIND
    required_permission = _permissions(status_change.KIND)


class PoolMoveViewSet(_DocumentViewSet):
    kind = pool_move.KIND
    required_permission = _permissions(pool_move.KIND)
