"""Thin views of the inventory API.

Scope (invariant 12): a row of one warehouse's pool needs that warehouse in the caller's scope. An organization-wide
pool adds up every warehouse, so only an organization-wide scope sees it. Anything else is a 404."""

from __future__ import annotations

from django.db.models import QuerySet
from rest_framework import mixins

from core.organizations.api.views import OrgScopedViewSet
from core.organizations.models import Organization

from .. import selectors
from ..models import ItemValuation
from . import serializers as s

VIEW_VALUE = "inventory.stock.view_value"


class ItemValuationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, OrgScopedViewSet):
    serializer_class = s.ItemValuationSerializer
    queryset = ItemValuation.objects.none()
    required_permission = {"list": VIEW_VALUE, "retrieve": VIEW_VALUE}
    warehouse_field = "warehouse_id"
    filter_fields = ("item", "warehouse", "method")
    search_fields = ("item__code", "item__name_en", "item__name_bn")
    ordering_fields = ("item__code", "qty", "value")

    def scoped_queryset(self, organization: Organization) -> QuerySet[ItemValuation]:
        return selectors.item_valuations(organization).order_by("item__code", "warehouse_id", "id")
