"""Thin views of the master data API. Reading needs `masterdata.item.view`; changing a unit or conversion needs
`masterdata.uom.manage`; changing a category, item type, brand or manufacturer needs `masterdata.category.manage`."""

from __future__ import annotations

from typing import Any, ClassVar, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response

from core.accounts.models import User
from core.organizations.api.views import OrgScopedViewSet
from core.organizations.context import current_organization
from core.organizations.models import Organization
from core.rbac.api.permissions import RequiresPermission

from .. import selectors, services
from . import serializers as s

VIEW = "masterdata.item.view"
SUPPLIER_VIEW = "masterdata.supplier.view"
MANAGE_UOM = services.MANAGE_UOM
MANAGE_CATEGORY = services.MANAGE_CATEGORY


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


class MasterViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    """List, read, create, change, deactivate (DELETE) and reactivate one kind of master. Subclasses name the
    serializers and the service functions; nothing else lives here."""

    filter_fields: ClassVar[tuple[str, ...]] = ("code", "is_active")
    search_fields: ClassVar[tuple[str, ...]] = ("code", "name_en", "name_bn")
    ordering_fields: ClassVar[tuple[str, ...]] = ("code", "name_en", "created_at")
    manage: ClassVar[str]
    input_serializer: ClassVar[type[Any]]
    update_serializer: ClassVar[type[Any]]
    selector: ClassVar[Any] = None
    create_service: ClassVar[Any] = None
    update_service: ClassVar[Any] = None
    active_service: ClassVar[Any] = None

    @classmethod
    def permissions_for(cls, manage: str) -> dict[str, str]:
        return {
            "list": VIEW, "retrieve": VIEW, "create": manage, "partial_update": manage, "destroy": manage,
            "reactivate": manage,
        }  # fmt: skip

    def _out(self, row: Any) -> Any:
        return cast(type[Any], self.serializer_class)(row, context=self.get_serializer_context()).data

    def _call(self, name: str, *args: Any) -> Any:
        return getattr(type(self), name)(*args)

    def scoped_queryset(self, organization: Organization) -> Any:
        return self._call("selector", organization)

    def get_serializer_class(self) -> Any:
        return type(self).update_serializer if self.action == "partial_update" else self.serializer_class

    @extend_schema(request=s.UOMInputSerializer, responses={201: s.UOMSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        cls = type(self)
        data = _validated(cls.input_serializer, request)
        row = self._call("create_service", _actor(request), self.organization(), data)
        return Response(self._out(row), status=status.HTTP_201_CREATED)

    @extend_schema(responses=s.UOMSerializer)
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        cls = type(self)
        row = self.get_object()
        data = _validated(cls.update_serializer, request, partial=True)
        return Response(self._out(self._call("update_service", _actor(request), row, data)))

    @extend_schema(request=None, responses=s.UOMSerializer)
    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates the row (it is never deleted)."""
        row = self._call("active_service", _actor(request), self.get_object(), False)
        return Response(self._out(row))

    @extend_schema(request=None, responses=s.UOMSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        row = self._call("active_service", _actor(request), self.get_object(), True)
        return Response(self._out(row))


class UOMViewSet(MasterViewSet):
    serializer_class = s.UOMSerializer
    queryset = selectors.UOM.objects.none()
    manage = MANAGE_UOM
    required_permission = MasterViewSet.permissions_for(MANAGE_UOM)
    filter_fields = ("code", "is_active", "uom_class")
    input_serializer = s.UOMInputSerializer
    update_serializer = s.UOMUpdateSerializer
    selector = staticmethod(selectors.uoms)
    create_service = staticmethod(services.create_uom)
    update_service = staticmethod(services.update_uom)
    active_service = staticmethod(services.set_uom_active)


class ConversionViewSet(MasterViewSet):
    serializer_class = s.ConversionSerializer
    queryset = selectors.UOMConversion.objects.none()
    required_permission = MasterViewSet.permissions_for(MANAGE_UOM)
    filter_fields = ("is_active", "from_uom", "to_uom", "item")
    search_fields = ()
    ordering_fields = ("created_at",)
    input_serializer = s.ConversionInputSerializer
    update_serializer = s.ConversionUpdateSerializer
    selector = staticmethod(selectors.conversions)
    create_service = staticmethod(services.create_conversion)
    update_service = staticmethod(services.update_conversion)
    active_service = staticmethod(services.set_conversion_active)


class ItemTypeViewSet(MasterViewSet):
    serializer_class = s.ItemTypeSerializer
    queryset = selectors.ItemType.objects.none()
    required_permission = MasterViewSet.permissions_for(MANAGE_CATEGORY)
    filter_fields = ("code", "is_active", "default_tracking_mode")
    input_serializer = s.ItemTypeInputSerializer
    update_serializer = s.ItemTypeUpdateSerializer
    selector = staticmethod(selectors.item_types)
    create_service = staticmethod(services.create_item_type)
    update_service = staticmethod(services.update_item_type)
    active_service = staticmethod(services.set_item_type_active)


class BrandViewSet(MasterViewSet):
    serializer_class = s.BrandSerializer
    queryset = selectors.Brand.objects.none()
    required_permission = MasterViewSet.permissions_for(MANAGE_CATEGORY)
    input_serializer = s.PartnerInputSerializer
    update_serializer = s.PartnerUpdateSerializer
    selector = staticmethod(selectors.brands)
    create_service = staticmethod(services.create_brand)
    update_service = staticmethod(services.update_brand)
    active_service = staticmethod(services.set_brand_active)


class ManufacturerViewSet(MasterViewSet):
    serializer_class = s.ManufacturerSerializer
    queryset = selectors.Manufacturer.objects.none()
    required_permission = MasterViewSet.permissions_for(MANAGE_CATEGORY)
    input_serializer = s.PartnerInputSerializer
    update_serializer = s.PartnerUpdateSerializer
    selector = staticmethod(selectors.manufacturers)
    create_service = staticmethod(services.create_manufacturer)
    update_service = staticmethod(services.update_manufacturer)
    active_service = staticmethod(services.set_manufacturer_active)


class CategoryViewSet(MasterViewSet):
    serializer_class = s.CategorySerializer
    queryset = selectors.Category.objects.none()
    required_permission = {**MasterViewSet.permissions_for(MANAGE_CATEGORY), "move": MANAGE_CATEGORY}
    filter_fields = ("code", "is_active", "parent")
    ordering_fields = ("code", "name_en", "path")
    input_serializer = s.CategoryInputSerializer
    update_serializer = s.CategoryUpdateSerializer
    selector = staticmethod(selectors.categories)
    create_service = staticmethod(services.create_category)
    update_service = staticmethod(services.update_category)
    active_service = staticmethod(services.set_category_active)

    @extend_schema(request=s.CategoryMoveSerializer, responses=s.CategorySerializer)
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.CategoryMoveSerializer, request)
        category = services.move_category(_actor(request), self.get_object(), data["parent"])
        return Response(s.CategorySerializer(category).data)


class CategoryTreeView(GenericAPIView):
    """The whole category tree of the active organization (nested `children`)."""

    permission_classes = [RequiresPermission]
    required_permission = VIEW
    serializer_class = s.CategoryNodeSerializer
    pagination_class = None

    @extend_schema(responses=s.CategoryNodeSerializer(many=True))
    def get(self, request: Request) -> Response:
        include_inactive = request.query_params.get("include_inactive") in ("1", "true")
        return Response(selectors.category_tree(current_organization(request), include_inactive=include_inactive))


class ItemViewSet(MasterViewSet):
    """Items. `?search=` (names, SKU, legacy code, searchable custom fields), `?category=` (with its sub-categories),
    `?sku=`, `?cf.<code>=`, and the plain filters below."""

    serializer_class = s.ItemSerializer
    queryset = selectors.Item.objects.none()
    required_permission = {
        "list": VIEW, "retrieve": VIEW, "create": services.ITEM_CREATE, "partial_update": services.ITEM_EDIT,
        "destroy": services.ITEM_EDIT, "reactivate": services.ITEM_EDIT,
    }  # fmt: skip
    filter_fields = ("item_type", "brand", "manufacturer", "tracking_mode", "is_active", "is_returnable", "legacy_code")
    search_fields = ()
    ordering_fields = ("code", "name_en", "created_at")
    input_serializer = s.ItemInputSerializer
    update_serializer = s.ItemUpdateSerializer
    create_service = staticmethod(services.create_item)
    update_service = staticmethod(services.update_item)
    active_service = staticmethod(services.set_item_active)

    def scoped_queryset(self, organization: Organization) -> Any:
        rows = selectors.items(organization).select_related("organization")
        return selectors.filter_items(organization, rows, self.request.query_params)

    @extend_schema(responses=s.ItemSerializer(many=True))
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        rows = list(page) if page is not None else list(self.filter_queryset(self.get_queryset()))
        context = {**self.get_serializer_context(), "custom_values": selectors.custom_values_for(rows)}
        data = s.ItemSerializer(rows, many=True, context=context).data
        return self.get_paginated_response(data) if page is not None else Response(data)


class CustomFieldViewSet(MasterViewSet):
    serializer_class = s.CustomFieldSerializer
    queryset = selectors.CustomFieldDefinition.objects.none()
    required_permission = {**MasterViewSet.permissions_for(services.MANAGE_FIELD)}
    filter_fields = ("entity", "item_type", "data_type", "code", "is_active")
    search_fields = ("code", "label_en", "label_bn")
    ordering_fields = ("sort_order", "code", "created_at")
    input_serializer = s.CustomFieldInputSerializer
    update_serializer = s.CustomFieldUpdateSerializer
    selector = staticmethod(selectors.custom_fields)
    create_service = staticmethod(services.create_custom_field)
    update_service = staticmethod(services.update_custom_field)
    active_service = staticmethod(services.set_custom_field_active)


class SupplierViewSet(MasterViewSet):
    """Suppliers. `?search=` over code, names, contact, phone, e-mail, TIN and BIN; `?cf.<code>=`; `?rating=`."""

    serializer_class = s.SupplierSerializer
    queryset = selectors.Supplier.objects.none()
    required_permission = {
        "list": SUPPLIER_VIEW, "retrieve": SUPPLIER_VIEW, "create": services.MANAGE_SUPPLIER,
        "partial_update": services.MANAGE_SUPPLIER, "destroy": services.MANAGE_SUPPLIER,
        "reactivate": services.MANAGE_SUPPLIER,
    }  # fmt: skip
    filter_fields = ("code", "is_active", "rating")
    search_fields = ()
    input_serializer = s.SupplierInputSerializer
    update_serializer = s.SupplierUpdateSerializer
    create_service = staticmethod(services.create_supplier)
    update_service = staticmethod(services.update_supplier)
    active_service = staticmethod(services.set_supplier_active)

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.filter_suppliers(selectors.suppliers(organization), self.request.query_params)

    @extend_schema(responses=s.SupplierSerializer(many=True))
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        rows = list(page) if page is not None else list(self.filter_queryset(self.get_queryset()))
        context = {**self.get_serializer_context(), "custom_values": selectors.custom_values_for(rows, "SUPPLIER")}
        data = s.SupplierSerializer(rows, many=True, context=context).data
        return self.get_paginated_response(data) if page is not None else Response(data)


class PartyViewSet(MasterViewSet):
    """Receivers and customers. A party linked to a user, employee or unit shows that record's current name.
    `?search=` also searches the linked record; `?party_type=` takes one type or several (comma separated)."""

    serializer_class = s.PartySerializer
    queryset = selectors.Party.objects.none()
    required_permission = MasterViewSet.permissions_for(services.MANAGE_PARTY)
    filter_fields = ("is_active", "employee", "user", "org_unit")
    search_fields = ()
    ordering_fields = ("party_type", "name_en", "created_at")
    input_serializer = s.PartyInputSerializer
    update_serializer = s.PartyUpdateSerializer
    create_service = staticmethod(services.create_party)
    update_service = staticmethod(services.update_party)
    active_service = staticmethod(services.set_party_active)

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.filter_parties(selectors.parties(organization), self.request.query_params)
