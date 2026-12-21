"""Small reads the document screens need (6.4): statuses, adjustment reasons and how full the locations are."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response

from apps.warehouses import selectors as warehouses
from core.common.api.fields import QuantityField
from core.common.exceptions import NotFoundError

from .. import selectors
from .views_stock import VIEW, _LedgerViewSet


class StatusSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()
    available_for_issue = serializers.BooleanField()
    stock_state = serializers.CharField(allow_blank=True)


class ReasonSerializer(serializers.Serializer):
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()
    direction = serializers.CharField()


class MeasureSerializer(serializers.Serializer):
    capacity = QuantityField()
    used = QuantityField(allow_null=True)
    uom_code = serializers.CharField(allow_blank=True)


class UsageSerializer(serializers.Serializer):
    location = serializers.UUIDField()
    qty = MeasureSerializer(allow_null=True)
    weight = MeasureSerializer(allow_null=True)
    volume = MeasureSerializer(allow_null=True)


class UsageQuerySerializer(serializers.Serializer):
    warehouse = serializers.UUIDField()


class ReferenceViewSet(_LedgerViewSet):
    required_permission = {"statuses": VIEW, "reasons": VIEW}

    @extend_schema(responses=StatusSerializer(many=True))
    def statuses(self, request: Request) -> Response:
        rows = selectors.statuses(self.organization()).filter(is_active=True).order_by("-is_system", "code")
        return Response(StatusSerializer(rows, many=True).data)

    @extend_schema(responses=ReasonSerializer(many=True))
    def reasons(self, request: Request) -> Response:
        rows = selectors.adjustment_reasons(self.organization())
        return Response(ReasonSerializer(rows, many=True).data)


class LocationUsageViewSet(_LedgerViewSet):
    """Needs `inventory.stock.view` for the warehouse: the use is made of its stock."""

    required_permission = {"list": VIEW}

    @extend_schema(parameters=[UsageQuerySerializer], responses=UsageSerializer(many=True))
    def list(self, request: Request) -> Response:
        warehouse_id = self.query(UsageQuerySerializer)["warehouse"]
        organization = self.organization()
        found = warehouses.warehouses_in_scope(organization, self.current_scope()).filter(pk=warehouse_id)
        if not found.exists():
            raise NotFoundError()
        return Response(UsageSerializer(selectors.location_usage(organization, warehouse_id), many=True).data)
