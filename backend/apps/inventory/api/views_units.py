"""Lots, serialized units and identifiers (5.4). Thin: the rules are in `services/`.

Scope (invariant 12): a unit belongs to the warehouse it is in, or last left; its history shows only the movements in
the caller's warehouses; a unit's or location's identifier follows it. Lots and the identifiers of items and lots are
organization-wide: they say nothing about where stock is. Out of scope is 404."""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

from .. import selectors
from ..models import InventoryIdentifier, InventoryLot, InventoryUnit
from ..services import identifiers, units
from . import serializers_units as s

VIEW = "inventory.stock.view"
VIEW_VALUE = "inventory.stock.view_value"
RECEIVE = "inventory.stock_in.post"
IDENTIFY = "identification.identifier.manage"


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)  # RequiresPermission lets nobody else through
    return request.user


def _data(serializer_class: Any, request: Request, **kwargs: Any) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


class LotViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.LotSerializer
    queryset = InventoryLot.objects.none()
    required_permission = {"list": VIEW, "retrieve": VIEW, "create": RECEIVE, "partial_update": RECEIVE}
    filter_fields = ("item", "supplier", "lot_no")
    search_fields = ("lot_no", "item__code", "item__name_en", "item__name_bn")
    ordering_fields = ("lot_no", "expiry_date", "created_at")

    def scoped_queryset(self, organization: Organization) -> QuerySet[InventoryLot]:
        return selectors.lots(organization)

    def filter_queryset(self, queryset: QuerySet[Any]) -> QuerySet[Any]:
        rows = super().filter_queryset(queryset)
        if self.action != "list":
            return rows
        query = s.LotQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        lookups = {"expiry_from": "expiry_date__gte", "expiry_to": "expiry_date__lte"}
        return rows.filter(**{lookups[name]: value for name, value in query.validated_data.items()})

    @extend_schema(parameters=[s.LotQuerySerializer])
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    @extend_schema(request=s.LotCreateSerializer, responses=s.LotSerializer)
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _data(s.LotCreateSerializer, request)
        lot = units.create_lot(_actor(request), self.organization(), data)
        return Response(s.LotSerializer(lot).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.LotUpdateSerializer, responses=s.LotSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _data(s.LotUpdateSerializer, request, partial=True)
        lot = units.update_lot(_actor(request), self.get_object(), data, self.current_scope())
        return Response(s.LotSerializer(lot).data)


class UnitViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    serializer_class = s.UnitSerializer
    queryset = InventoryUnit.objects.none()
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "children": VIEW, "history": VIEW, "attach": RECEIVE, "detach": RECEIVE,
    }  # fmt: skip
    warehouse_field = "current_warehouse_id"
    filter_fields = ("item", "lot", "current_warehouse", "current_location", "status", "parent_unit", "oid")
    search_fields = ("oid", "serial_no", "item__code", "item__name_en", "item__name_bn")
    ordering_fields = ("oid", "serial_no", "created_at")

    def scoped_queryset(self, organization: Organization) -> QuerySet[InventoryUnit]:
        return selectors.units(organization)

    def get_serializer_context(self) -> dict[str, Any]:
        context = dict(super().get_serializer_context())
        if not getattr(self, "swagger_fake_view", False):
            # costs are shown only for warehouses the caller may see values of
            context["value_scope"] = effective_scope(_actor(self.request), self.organization(), VIEW_VALUE)
        return context

    @extend_schema(responses=s.UnitSerializer(many=True))
    @action(detail=True, methods=["get"])
    def children(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        parent = self.get_object()
        rows = self.get_queryset().filter(parent_unit=parent)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @extend_schema(responses=s.UnitMovementSerializer(many=True))
    @action(detail=True, methods=["get"])
    def history(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        unit = self.get_object()
        scope = self.current_scope()
        warehouses = None if scope is None or scope.everything else scope.warehouse_ids
        page = self.paginate_queryset(selectors.unit_history(unit, warehouses))
        return self.get_paginated_response(s.UnitMovementSerializer(page, many=True).data)

    @extend_schema(request=s.AttachSerializer, responses=s.UnitSerializer)
    @action(detail=True, methods=["post"])
    def attach(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        unit = self.get_object()
        parent = _data(s.AttachSerializer, request)["parent"]
        if not self.get_queryset().filter(pk=parent).exists():  # a parent outside the scope does not exist
            raise NotFoundError()
        unit = units.attach(_actor(request), unit, parent)
        return Response(self.get_serializer(self.get_queryset().get(pk=unit.pk)).data)

    @extend_schema(request=None, responses=s.UnitSerializer)
    @action(detail=True, methods=["post"])
    def detach(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        unit = units.detach(_actor(request), self.get_object())
        return Response(self.get_serializer(self.get_queryset().get(pk=unit.pk)).data)


class IdentifierViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, OrgScopedViewSet):
    serializer_class = s.IdentifierSerializer
    queryset = InventoryIdentifier.objects.none()
    required_permission = {"list": VIEW, "retrieve": VIEW, "create": IDENTIFY, "deactivate": IDENTIFY}
    filter_fields = ("target_type", "target_id", "technology", "value", "is_active", "is_internal")
    search_fields = ("value",)
    ordering_fields = ("value", "created_at")

    def scoped_queryset(self, organization: Organization) -> QuerySet[InventoryIdentifier]:
        return selectors.identifiers(organization)

    def apply_scope(self, queryset: QuerySet[Any]) -> QuerySet[Any]:
        scope = self.current_scope()
        if scope is None or scope.everything:
            return queryset
        return selectors.identifiers_in_warehouses(queryset, self.organization(), scope.warehouse_ids)

    @extend_schema(request=s.IdentifierCreateSerializer, responses=s.IdentifierSerializer)
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _data(s.IdentifierCreateSerializer, request)
        row = identifiers.register(_actor(request), self.organization(), data, self.current_scope())
        return Response(s.IdentifierSerializer(row).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=s.IdentifierSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(s.IdentifierSerializer(identifiers.deactivate(_actor(request), self.get_object())).data)
