"""Pools, grades and each item's pool list (CR-101). Thin: the rules are in `services/pools.py`.

Reading needs `inventory.stock.view`, changing `inventory.pool.manage`. They are organization-wide: they say nothing
about where stock is."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.masterdata.models import Item
from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization

from ..models import ItemPool, StockGrade, StockPool
from ..services import pools
from .views_stock import VIEW, _LedgerViewSet

MANAGE = "inventory.pool.manage"


class _DimensionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    code = serializers.CharField(max_length=30)
    name_en = serializers.CharField(max_length=100)
    name_bn = serializers.CharField(max_length=100, required=False, allow_blank=True)
    sort = serializers.IntegerField(required=False, min_value=0, max_value=100000)
    is_active = serializers.BooleanField(required=False)
    is_default = serializers.BooleanField(read_only=True)


class PoolSerializer(_DimensionSerializer):
    color = serializers.RegexField(r"^(#[0-9a-fA-F]{6})?$", required=False, allow_blank=True)


class GradeSerializer(_DimensionSerializer):
    value_factor = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, min_value=0)


class ItemPoolsSerializer(serializers.Serializer[dict[str, object]]):
    pools = serializers.ListField(child=serializers.UUIDField(), max_length=200)


class _DimensionViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    """Like the other simple masters: a paged list, create, change, deactivate (DELETE) and reactivate."""

    model: type[StockPool] | type[StockGrade]
    serializer_class: type[_DimensionSerializer]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "create": MANAGE, "partial_update": MANAGE, "destroy": MANAGE,
        "reactivate": MANAGE,
    }  # fmt: skip
    filter_fields = ("code", "is_active")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en", "sort", "created_at")

    def scoped_queryset(self, organization: Organization) -> QuerySet[Any]:
        return self.model.objects.for_org(organization).order_by("sort", "code")

    def _one(self, row: Any, code: int = status.HTTP_200_OK) -> Response:
        return Response(self.serializer_class(row).data, status=code)

    def _change(self, request: Request, data: dict[str, Any]) -> Response:
        row = self.get_object()
        actor = request.user
        assert isinstance(actor, User)  # RequiresPermission lets nobody else through
        return self._one(pools.update(self.model, actor, self.organization(), row.pk, data))

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        actor = request.user
        assert isinstance(actor, User)
        row = pools.create(self.model, actor, self.organization(), serializer.validated_data)
        return self._one(row, status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return self._change(request, dict(serializer.validated_data))

    @extend_schema(request=None)
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates the row (it is never deleted)."""
        return self._change(request, {"is_active": False})

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._change(request, {"is_active": True})


@extend_schema(tags=["stock-pools"])
class PoolViewSet(_DimensionViewSet):
    model = StockPool
    serializer_class = PoolSerializer
    queryset = StockPool.objects.none()


@extend_schema(tags=["stock-grades"])
class GradeViewSet(_DimensionViewSet):
    model = StockGrade
    serializer_class = GradeSerializer
    queryset = StockGrade.objects.none()


class ItemPoolViewSet(_LedgerViewSet):
    serializer_class = ItemPoolsSerializer
    queryset = ItemPool.objects.none()
    http_method_names = ["get", "put", "head", "options"]
    required_permission = {"retrieve": VIEW, "update": MANAGE}

    @extend_schema(responses=ItemPoolsSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        organization = self.organization()
        if not Item.objects.filter(organization=organization, pk=pk).exists():
            raise NotFoundError()
        rows = ItemPool.objects.for_org(organization).filter(item_id=pk).order_by("pool__sort", "pool__code")
        return Response({"pools": [str(x) for x in rows.values_list("pool_id", flat=True)]})

    @extend_schema(request=ItemPoolsSerializer, responses=ItemPoolsSerializer)
    def update(self, request: Request, pk: uuid.UUID) -> Response:
        serializer = ItemPoolsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        made = pools.set_item_pools(
            self.user(), self.organization(), pk, serializer.validated_data["pools"]
        )  # fmt: skip
        return Response({"pools": [str(x) for x in made]})
