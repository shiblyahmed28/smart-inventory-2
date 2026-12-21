"""Stock enquiry, ledger, bin card, transactions and reversal (5.5). Thin: reads are in `selectors.py`, the reversal
in `services/posting.py`.

Every list starts from the warehouses of the caller's scope (invariant 12), so totals never count a hidden one.
Costs and values show only for warehouses where the caller also holds `inventory.stock.view_value`."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.masterdata import selectors as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.common.api.filters import WhitelistFilterBackend
from core.common.api.pagination import CursorPagination
from core.common.exceptions import NotFoundError, PermissionDeniedError
from core.common.idempotency import idempotent
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from .. import selectors
from ..models import InventoryBalance, InventoryMovement, InventoryTransaction
from ..services.documents import opening
from ..services.posting import reverse_transaction
from . import serializers_stock as s

VIEW = "inventory.stock.view"
VIEW_VALUE = "inventory.stock.view_value"
REVERSE = "inventory.transaction.reverse"


class NewestFirst(CursorPagination):
    ordering = "-id"  # UUIDv7


class _LedgerViewSet(OrgScopedViewSet):
    filter_backends = [WhitelistFilterBackend]
    filter_fields: tuple[str, ...] = ()  # the filters are the query serializers' fields
    http_method_names = ["get", "post", "head", "options"]

    def user(self) -> User:
        assert isinstance(self.request.user, User)  # RequiresPermission lets nobody else through
        return self.request.user

    def warehouses_of(self, permission: str) -> Collection[uuid.UUID] | None:
        """The warehouses `permission` reaches; None for all."""
        scope = effective_scope(self.user(), self.organization(), permission)
        return None if scope.everything else (scope.warehouse_ids if scope.granted else frozenset())

    def visible(self) -> Collection[uuid.UUID] | None:
        scope = self.current_scope()
        return None if scope is None or scope.everything else scope.warehouse_ids

    def query(self, serializer_class: Any) -> dict[str, Any]:
        serializer = serializer_class(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    def with_values(self) -> dict[str, Any]:
        return {"value_warehouses": self.warehouses_of(VIEW_VALUE)}


class StockViewSet(_LedgerViewSet):
    serializer_class = s.StockRowSerializer
    queryset = InventoryBalance.objects.none()
    required_permission = {"list": VIEW, "available": VIEW}

    @extend_schema(parameters=[s.StockQuerySerializer], responses=s.StockPageSerializer)
    def list(self, request: Request) -> Response:
        filters = self.query(s.StockQuerySerializer)
        balances = selectors.stock_balances(self.organization(), self.visible(), filters)
        context = self.with_values()
        page = self.paginate_queryset(selectors.stock_rows(balances))
        response = self.get_paginated_response(s.StockRowSerializer(page, many=True, context=context).data)
        by_status = bool(filters.get("status") or filters.get("status_code"))
        totals = selectors.stock_totals(balances, context["value_warehouses"], by_status=by_status)
        response.data["totals"] = s.StockTotalsSerializer(totals).data
        return response

    @extend_schema(parameters=[s.StockQuerySerializer], responses=s.AvailableRowSerializer(many=True))
    @action(detail=False, methods=["get"])
    def available(self, request: Request) -> Response:
        filters = self.query(s.StockQuerySerializer)
        page = self.paginate_queryset(selectors.stock_available(self.organization(), self.visible(), filters))
        return self.get_paginated_response(s.AvailableRowSerializer(page, many=True).data)


class MovementViewSet(_LedgerViewSet):
    serializer_class = s.MovementSerializer
    queryset = InventoryMovement.objects.none()
    pagination_class = NewestFirst
    required_permission = {"list": VIEW}

    @extend_schema(parameters=[s.MovementQuerySerializer], responses=s.MovementSerializer(many=True))
    def list(self, request: Request) -> Response:
        filters = self.query(s.MovementQuerySerializer)
        page = self.paginate_queryset(selectors.movements(self.organization(), self.visible(), filters))
        return self.get_paginated_response(s.MovementSerializer(page, many=True, context=self.with_values()).data)


class BinCardViewSet(_LedgerViewSet):
    serializer_class = s.BinCardLineSerializer
    queryset = InventoryMovement.objects.none()
    required_permission = {"retrieve": VIEW}

    @extend_schema(parameters=[s.BinCardQuerySerializer], responses=s.BinCardSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        organization: Organization = self.organization()
        item = masterdata.items(organization).filter(pk=pk).select_related("base_uom").first()
        if item is None:
            raise NotFoundError()
        query = self.query(s.BinCardQuerySerializer)
        warehouse = warehouses.warehouses_in_scope(organization, self.current_scope()).filter(pk=query["warehouse"])
        found = warehouse.first()
        if found is None:
            raise NotFoundError()
        card = selectors.bin_card(organization, item.pk, found.pk, query.get("date_from"), query.get("date_to"))
        page = self.paginate_queryset(card.lines) or []
        running = card.before(page[0]) if page else card.opening
        rows = []
        for line in page:
            running += line["qty_in"] - line["qty_out"]
            rows.append({**line, "balance": running})
        response = self.get_paginated_response(s.BinCardLineSerializer(rows, many=True).data)
        head = {
            "item": item.pk, "item_code": item.code, "warehouse": found.pk, "warehouse_code": found.code,
            "uom_code": item.base_uom.code, "opening_balance": card.opening, "closing_balance": card.closing,
        }  # fmt: skip
        response.data.update(s.BinCardHeadSerializer(head).data)
        return response


class TransactionViewSet(_LedgerViewSet):
    serializer_class = s.TransactionSerializer
    queryset = InventoryTransaction.objects.none()
    pagination_class = NewestFirst
    required_permission = {"list": VIEW, "retrieve": VIEW, "reverse": REVERSE}

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.transactions(organization, None, {})

    warehouse_field = "warehouse_id"

    def detail_of(self, txn: InventoryTransaction, warnings: tuple[str, ...] = ()) -> dict[str, Any]:
        """One transaction with its lines and movements. A dispatch's other warehouse is left out for someone who
        may not see it."""
        seen = self.warehouses_of(VIEW)
        context = {**self.with_values(), "visible": seen}
        context["lines"] = selectors.transaction_lines(txn)
        context["movements"] = selectors.movements(txn.organization, seen, {"txn": txn.pk}).order_by("id")
        data = dict(s.TransactionDetailSerializer(txn, context=context).data)
        data["warnings"] = list(warnings)
        return data

    @extend_schema(parameters=[s.TransactionQuerySerializer], responses=s.TransactionSerializer(many=True))
    def list(self, request: Request) -> Response:
        filters = self.query(s.TransactionQuerySerializer)
        rows = selectors.transactions(self.organization(), self.visible(), filters)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.TransactionSerializer(page, many=True, context=self.with_values()).data)

    @extend_schema(responses=s.TransactionDetailSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        return Response(self.detail_of(self.get_object()))

    # A transaction of a stock document is reversed here too; the document then shows as reversed (D-064).
    @extend_schema(request=s.ReverseSerializer, responses=s.TransactionDetailSerializer)
    @action(detail=True, methods=["post"])
    @idempotent
    def reverse(self, request: Request, pk: uuid.UUID) -> Response:
        txn = self.get_object()
        serializer = s.ReverseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        allowed = self.visible()  # of the reverse permission
        if allowed is not None and not selectors.touched_warehouses(txn) <= set(allowed):
            raise PermissionDeniedError(
                "This transaction also changed a warehouse you may not reverse in.",
                message_bn="এই লেনদেন এমন গুদামও বদলেছে যেখানে রিভার্স করার অনুমতি আপনার নেই।",
                code="scope_too_narrow",
            )
        result = reverse_transaction(txn, self.user(), serializer.validated_data["reason"])
        reversal = self.get_queryset().get(pk=result.transaction.pk)
        return Response(self.detail_of(reversal, result.warnings), status=status.HTTP_201_CREATED)


class OpeningStockViewSet(TransactionViewSet):
    """Post opening stock (6.1). The posted transaction is read back through `/transactions/`."""

    required_permission = {"create": opening.PERMISSION}

    @extend_schema(request=s.OpeningStockSerializer, responses={201: s.TransactionDetailSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        serializer = s.OpeningStockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lines = [
            opening.OpeningLine(
                item_id=x["item"],
                location_id=x["location"],
                qty=x["qty"],
                uom_id=x.get("uom"),
                unit_cost=x.get("unit_cost"),
                lot_id=x.get("lot"),
                lot_no=x.get("lot_no", ""),
                mfg_date=x.get("mfg_date"),
                expiry_date=x.get("expiry_date"),
                serial_no=x.get("serial_no", ""),
                remarks=x.get("remarks", ""),
                pool_id=x.get("pool"),
                grade_id=x.get("grade"),
            )
            for x in data["lines"]
        ]
        result = opening.post_opening(
            self.user(),
            self.organization(),
            data["warehouse"],
            lines,
            request.headers["Idempotency-Key"],
            data.get("remarks", ""),
        )
        txn = selectors.transactions(self.organization(), None, {}).get(pk=result.transaction.pk)
        return Response(self.detail_of(txn, result.warnings), status=status.HTTP_201_CREATED)
