"""Thin views of the warehouses API. Reading needs `warehouses.warehouse.view`; creating a warehouse
`warehouses.warehouse.create`; changing or deactivating one `warehouses.warehouse.edit`; changing a location, the
levels or making locations in bulk `warehouses.location.manage`.

Scope (invariant 12): the warehouses the caller's scope lists (named directly, or those of an organization unit), and
the locations of those. A row outside the caller's scope is a 404."""

from __future__ import annotations

import uuid
from typing import Any, cast

from django.db.models import QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response

from apps.masterdata import selectors as masterdata_selectors
from core.accounts.models import User
from core.common.exceptions import NotFoundError, ValidationFailed
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.context import current_organization
from core.organizations.models import Organization
from core.rbac.api.permissions import RequiresPermission

from .. import selectors, services
from ..models import ItemTypeWarehouseRule, ItemWarehousePolicy, Location, Warehouse
from . import serializers as s

VIEW = "warehouses.warehouse.view"
CREATE = services.WAREHOUSE_CREATE
EDIT = services.WAREHOUSE_EDIT
MANAGE = services.MANAGE_LOCATION
POLICY = services.MANAGE_POLICY


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


def _flag(request: Request, name: str) -> bool:
    """A yes/no query parameter: 1 / true, 0 / false, or absent (no). Anything else is a 400, not a silent no."""
    value = request.query_params.get(name, "").strip().lower()
    if value in ("", "0", "false"):
        return False
    if value in ("1", "true"):
        return True
    raise ValidationFailed(
        f"{name} must be 1, 0, true or false.",
        message_bn=f"{name} এর মান 1, 0, true বা false হতে হবে।",
        details=[{"field": name, "code": "invalid", "message": f"{name} must be 1, 0, true or false."}],
    )


class WarehouseViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.WarehouseSerializer
    queryset = Warehouse.objects.none()
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "locations": VIEW, "team": VIEW, "create": CREATE, "partial_update": EDIT,
        "destroy": EDIT, "reactivate": EDIT,
    }  # fmt: skip
    warehouse_field = "id"
    filter_fields = ("code", "is_active", "status", "warehouse_type", "org_unit")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en", "created_at")

    def scoped_queryset(self, organization: Organization) -> QuerySet[Warehouse]:
        return selectors.warehouses(organization)

    def _out(self, warehouse: Warehouse) -> Any:
        found = self.scoped_queryset(self.organization()).get(pk=warehouse.pk)  # with its location count
        return s.WarehouseSerializer(found).data

    @extend_schema(responses=s.WarehouseSerializer(many=True))
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        rows = list(page) if page is not None else list(queryset)
        values = masterdata_selectors.custom_values_for(rows, "WAREHOUSE")
        context = {**self.get_serializer_context(), "custom_values": values}
        data = s.WarehouseSerializer(rows, many=True, context=context).data
        return self.get_paginated_response(data) if page is not None else Response(data)

    @extend_schema(request=s.WarehouseInputSerializer, responses={201: s.WarehouseSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.WarehouseInputSerializer, request)
        warehouse = services.create_warehouse(_actor(request), self.organization(), data)
        return Response(self._out(warehouse), status=status.HTTP_201_CREATED)

    @extend_schema(request=s.WarehouseUpdateSerializer, responses=s.WarehouseSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        warehouse = self.get_object()
        data = _validated(s.WarehouseUpdateSerializer, request, partial=True)
        return Response(self._out(services.update_warehouse(_actor(request), warehouse, data)))

    @extend_schema(request=None, responses=s.WarehouseSerializer)
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates the warehouse (status INACTIVE). It is never deleted."""
        warehouse = services.set_warehouse_active(_actor(request), self.get_object(), False)
        return Response(self._out(warehouse))

    @extend_schema(request=None, responses=s.WarehouseSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        warehouse = services.set_warehouse_active(_actor(request), self.get_object(), True)
        return Response(self._out(warehouse))

    @extend_schema(responses=s.LocationSerializer(many=True))
    @action(detail=True, methods=["get"])
    def locations(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """The warehouse's location tree (nested `children`). `?include_inactive=1` also lists deactivated ones."""
        tree = selectors.location_tree(self.get_object(), include_inactive=_flag(request, "include_inactive"))
        return Response(tree)

    @extend_schema(
        parameters=[
            OpenApiParameter("include_organization_wide", bool, description="Also list whole-organization roles")
        ],
        responses=s.TeamGroupSerializer(many=True),
    )
    @action(detail=True, methods=["get"])
    def team(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Who works in this warehouse, grouped by role. Read from the role assignments (no in-charge fields). Roles
        held for the whole organization are listed only with `?include_organization_wide=1`."""
        warehouse = self.get_object()
        groups = selectors.team(
            self.organization(), warehouse, include_organization_wide=_flag(request, "include_organization_wide")
        )
        return Response(s.TeamGroupSerializer(groups, many=True).data)  # type: ignore[arg-type]


class LocationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.LocationSerializer
    queryset = Location.objects.none()
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "create": MANAGE, "partial_update": MANAGE, "destroy": MANAGE,
        "reactivate": MANAGE, "move": MANAGE, "bulk": MANAGE,
    }  # fmt: skip
    warehouse_field = "warehouse_id"
    filter_fields = ("warehouse", "parent", "status", "is_active", "system_type", "code", "full_code")
    search_fields = ("code", "full_code", "name_en", "name_bn")
    ordering_fields = ("full_code", "code", "created_at")

    def scoped_queryset(self, organization: Organization) -> QuerySet[Location]:
        return selectors.locations(organization)

    def _warehouse(self, pk: Any) -> Warehouse:
        """The warehouse a request body names; one outside the caller's scope or organization is a 404."""
        return services.get_warehouse_or_404(self.organization(), self.current_scope(), pk)

    def _out(self, location: Location) -> Any:
        found = self.scoped_queryset(self.organization()).get(pk=location.pk)
        return s.LocationSerializer(found).data

    @extend_schema(request=s.LocationInputSerializer, responses={201: s.LocationSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.LocationInputSerializer, request)
        warehouse = self._warehouse(data.pop("warehouse"))
        location = services.create_location(_actor(request), warehouse, data)
        return Response(self._out(location), status=status.HTTP_201_CREATED)

    @extend_schema(request=s.LocationUpdateSerializer, responses=s.LocationSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        location = self.get_object()
        data = _validated(s.LocationUpdateSerializer, request, partial=True)
        return Response(self._out(services.update_location(_actor(request), location, data)))

    @extend_schema(request=None, responses=s.LocationSerializer)
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates the location (status INACTIVE). A location is never deleted: stock history points at it."""
        return Response(self._out(services.set_location_active(_actor(request), self.get_object(), False)))

    @extend_schema(request=None, responses=s.LocationSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(self._out(services.set_location_active(_actor(request), self.get_object(), True)))

    @extend_schema(request=s.LocationMoveSerializer, responses=s.LocationSerializer)
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.LocationMoveSerializer, request)
        return Response(self._out(services.move_location(_actor(request), self.get_object(), data["parent"])))

    @extend_schema(request=s.BulkLocationSerializer, responses={201: s.BulkResultSerializer})
    @action(detail=False, methods=["post"])
    def bulk(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Make a branch of locations in one call (all or nothing); `preview: true` only returns the codes."""
        data = _validated(s.BulkLocationSerializer, request)
        warehouse = self._warehouse(data["warehouse"])
        result = services.bulk_create_locations(
            _actor(request), warehouse, parent_id=data.get("parent"), levels=data["levels"],
            skip_existing=data["skip_existing"], preview=data["preview"],
        )  # fmt: skip
        body = {
            "count": len(result.created), "existing": result.existing, "preview": data["preview"],
            "full_codes": result.full_codes,
        }  # fmt: skip
        return Response(body, status=status.HTTP_200_OK if data["preview"] else status.HTTP_201_CREATED)


class ItemWarehousePolicyViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    """What a warehouse does with an item. Reading needs `warehouses.warehouse.view`, writing
    `warehouses.policy.manage`; both reach only the warehouses of the caller's scope. `DELETE` removes the policy (back
    to the default)."""

    serializer_class = s.ItemPolicySerializer
    queryset = ItemWarehousePolicy.objects.none()
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "create": POLICY, "partial_update": POLICY, "destroy": POLICY,
    }  # fmt: skip
    warehouse_field = "warehouse_id"
    filter_fields = ("item", "warehouse", "is_allowed", "abc_class")
    search_fields = ("item__code", "item__name_en", "item__name_bn", "warehouse__code")
    ordering_fields = ("created_at",)

    def scoped_queryset(self, organization: Organization) -> QuerySet[ItemWarehousePolicy]:
        return selectors.item_policies(organization)

    def _out(self, policy: ItemWarehousePolicy) -> Any:
        return s.ItemPolicySerializer(self.scoped_queryset(self.organization()).get(pk=policy.pk)).data

    @extend_schema(request=s.ItemPolicyInputSerializer, responses={201: s.ItemPolicySerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.ItemPolicyInputSerializer, request)
        warehouse = services.get_warehouse_or_404(self.organization(), self.current_scope(), data.pop("warehouse"))
        return Response(
            self._out(services.create_item_policy(_actor(request), warehouse, data)), status=status.HTTP_201_CREATED
        )

    @extend_schema(request=s.ItemPolicyUpdateSerializer, responses=s.ItemPolicySerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        policy = self.get_object()
        data = _validated(s.ItemPolicyUpdateSerializer, request, partial=True)
        return Response(self._out(services.update_item_policy(_actor(request), policy, data)))

    @extend_schema(request=None, responses={204: None})
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        services.delete_item_policy(_actor(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class ItemTypeWarehouseRuleViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    """Whether a warehouse may hold a whole item type. Same permissions and scope as the item policies."""

    serializer_class = s.TypeRuleSerializer
    queryset = ItemTypeWarehouseRule.objects.none()
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "create": POLICY, "partial_update": POLICY, "destroy": POLICY,
    }  # fmt: skip
    warehouse_field = "warehouse_id"
    filter_fields = ("item_type", "warehouse", "is_allowed")
    search_fields = ("item_type__code", "item_type__name_en", "warehouse__code")
    ordering_fields = ("created_at",)

    def scoped_queryset(self, organization: Organization) -> QuerySet[ItemTypeWarehouseRule]:
        return selectors.type_rules(organization)

    def _out(self, rule: ItemTypeWarehouseRule) -> Any:
        return s.TypeRuleSerializer(self.scoped_queryset(self.organization()).get(pk=rule.pk)).data

    @extend_schema(request=s.TypeRuleInputSerializer, responses={201: s.TypeRuleSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.TypeRuleInputSerializer, request)
        warehouse = services.get_warehouse_or_404(self.organization(), self.current_scope(), data.pop("warehouse"))
        return Response(
            self._out(services.create_type_rule(_actor(request), warehouse, data)), status=status.HTTP_201_CREATED
        )

    @extend_schema(request=s.TypeRuleUpdateSerializer, responses=s.TypeRuleSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        rule = self.get_object()
        data = _validated(s.TypeRuleUpdateSerializer, request, partial=True)
        return Response(self._out(services.update_type_rule(_actor(request), rule, data)))

    @extend_schema(request=None, responses={204: None})
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        services.delete_type_rule(_actor(request), self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class LocationLevelView(GenericAPIView):
    """The names of the location levels. `GET ?warehouse=<id>` is what applies to that warehouse (its own set, else the
    organization's); without it, the organization's default set. `PUT` replaces a set (`levels` in order from the top);
    an empty list for a warehouse removes its own set."""

    permission_classes = [RequiresPermission]
    required_permission = {"get": VIEW, "put": MANAGE}
    serializer_class = s.LocationLevelSerializer
    pagination_class = None

    def _warehouse(self, pk: Any) -> Warehouse | None:
        if pk in (None, ""):
            return None
        try:
            wanted = uuid.UUID(str(pk))
        except ValueError:
            raise NotFoundError() from None
        organization = current_organization(self.request)
        warehouse = (
            selectors.warehouses_in_scope(organization, getattr(self.request, "scope", None)).filter(pk=wanted).first()
        )
        if warehouse is None:
            raise NotFoundError()
        return warehouse

    def _levels(self, organization: Organization, warehouse: Warehouse | None) -> list[dict[str, Any]]:
        rows = selectors.level_rows(organization, warehouse.pk if warehouse else None)
        scope = getattr(self.request, "scope", None)
        reachable = None if scope is None or scope.everything else scope.warehouse_ids
        deepest = selectors.levels_depth_in_use(organization, warehouse, reachable=reachable)
        return [
            {
                "id": row.pk, "warehouse": row.warehouse_id, "depth": row.depth, "name_en": row.name_en,
                "name_bn": row.name_bn, "in_use": row.depth <= deepest,
            }
            for row in rows
        ]  # fmt: skip

    @extend_schema(responses=s.LocationLevelSerializer(many=True))
    def get(self, request: Request) -> Response:
        warehouse = self._warehouse(request.query_params.get("warehouse"))
        rows = self._levels(current_organization(request), warehouse)
        return Response(s.LocationLevelSerializer(rows, many=True).data)  # type: ignore[arg-type]

    @extend_schema(request=s.LevelsInputSerializer, responses=s.LocationLevelSerializer(many=True))
    def put(self, request: Request) -> Response:
        data = _validated(s.LevelsInputSerializer, request)
        organization = current_organization(request)
        warehouse = self._warehouse(data.get("warehouse"))
        services.set_levels(_actor(request), organization, warehouse, data["levels"])
        rows = self._levels(organization, warehouse)
        return Response(s.LocationLevelSerializer(rows, many=True).data)  # type: ignore[arg-type]
