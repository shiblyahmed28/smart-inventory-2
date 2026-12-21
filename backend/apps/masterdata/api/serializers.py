"""Serializers of the master data API. Output serializers are read-only; the input ones validate shape only, and the
services decide everything else (own organization, active, depth, cycles)."""

from __future__ import annotations

import uuid

from rest_framework import serializers

from core.rbac.selectors import effective_scope

from ..models import (
    UOM,
    Brand,
    Category,
    CustomEntity,
    CustomFieldDefinition,
    DisplayFormat,
    FieldType,
    Item,
    ItemType,
    Manufacturer,
    Party,
    PartyType,
    RefEntity,
    Supplier,
    Tracking,
    UomClass,
    UOMConversion,
)

_MASTER = ["id", "code", "name_en", "name_bn", "is_active", "created_at", "updated_at"]


class UOMSerializer(serializers.ModelSerializer[UOM]):
    class Meta:
        model = UOM
        fields = [*_MASTER, "symbol", "uom_class", "decimals_allowed", "display_format"]
        read_only_fields = fields


class _Names(serializers.Serializer[None]):
    name_en = serializers.CharField(max_length=200)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)


class UOMInputSerializer(_Names):
    code = serializers.CharField(max_length=40)
    symbol = serializers.CharField(max_length=20, required=False, allow_blank=True)
    uom_class = serializers.ChoiceField(choices=UomClass.choices)
    decimals_allowed = serializers.BooleanField(required=False)
    display_format = serializers.ChoiceField(choices=DisplayFormat.choices, required=False)


class UOMUpdateSerializer(UOMInputSerializer):
    def get_fields(self) -> dict[str, serializers.Field]:  # code and class are fixed once created
        fields = super().get_fields()
        for name in ("code", "uom_class"):
            fields.pop(name)
        return fields


class ConversionSerializer(serializers.ModelSerializer[UOMConversion]):
    from_code = serializers.CharField(source="from_uom.code", read_only=True)
    to_code = serializers.CharField(source="to_uom.code", read_only=True)

    class Meta:
        model = UOMConversion
        fields = ["id", "from_uom", "from_code", "to_uom", "to_code", "factor", "item", "is_active"]
        read_only_fields = fields


class ConversionInputSerializer(serializers.Serializer[None]):
    from_uom = serializers.UUIDField()
    to_uom = serializers.UUIDField()
    factor = serializers.DecimalField(max_digits=24, decimal_places=12, min_value=0)
    item = serializers.UUIDField(required=False, allow_null=True)  # a rule for one item: may join any two units


class ConversionUpdateSerializer(serializers.Serializer[None]):
    factor = serializers.DecimalField(max_digits=24, decimal_places=12, min_value=0)


class CategorySerializer(serializers.ModelSerializer[Category]):
    depth = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = [*_MASTER, "parent", "path", "depth", "sku_prefix"]
        read_only_fields = fields


class CategoryInputSerializer(_Names):
    code = serializers.CharField(max_length=40)
    sku_prefix = serializers.CharField(max_length=20, required=False, allow_blank=True)
    parent = serializers.UUIDField(required=False, allow_null=True)  # type: ignore[assignment]


class CategoryUpdateSerializer(_Names):
    name_en = serializers.CharField(max_length=200, required=False)
    sku_prefix = serializers.CharField(max_length=20, required=False, allow_blank=True)


class CategoryMoveSerializer(serializers.Serializer[None]):
    parent = serializers.UUIDField(allow_null=True)  # type: ignore[assignment]


class CategoryNodeSerializer(serializers.Serializer[None]):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField(allow_blank=True)
    parent = serializers.UUIDField(allow_null=True)  # type: ignore[assignment]
    depth = serializers.IntegerField()
    is_active = serializers.BooleanField()
    children = serializers.ListField(child=serializers.DictField(), help_text="Same shape, recursively.")


class ItemTypeSerializer(serializers.ModelSerializer[ItemType]):
    class Meta:
        model = ItemType
        fields = [
            *_MASTER, "default_tracking_mode", "default_uom", "default_category", "is_returnable_default",
            "custody_days", "sku_prefix",
        ]  # fmt: skip
        read_only_fields = fields


class ItemTypeInputSerializer(_Names):
    code = serializers.CharField(max_length=40)
    default_tracking_mode = serializers.ChoiceField(choices=Tracking.choices, required=False)
    default_uom = serializers.UUIDField(required=False, allow_null=True)
    default_category = serializers.UUIDField(required=False, allow_null=True)
    is_returnable_default = serializers.BooleanField(required=False)
    custody_days = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=3650)
    sku_prefix = serializers.CharField(max_length=20, required=False, allow_blank=True)


class ItemTypeUpdateSerializer(ItemTypeInputSerializer):
    name_en = serializers.CharField(max_length=200, required=False)

    def get_fields(self) -> dict[str, serializers.Field]:
        fields = super().get_fields()
        fields.pop("code")
        return fields


class BrandSerializer(serializers.ModelSerializer[Brand]):
    class Meta:
        model = Brand
        fields = [*_MASTER, "country"]
        read_only_fields = fields


class ManufacturerSerializer(serializers.ModelSerializer[Manufacturer]):
    class Meta:
        model = Manufacturer
        fields = [*_MASTER, "country"]
        read_only_fields = fields


class PartnerInputSerializer(_Names):
    code = serializers.CharField(max_length=40)
    country = serializers.CharField(max_length=80, required=False, allow_blank=True)


class PartnerUpdateSerializer(_Names):
    name_en = serializers.CharField(max_length=200, required=False)
    country = serializers.CharField(max_length=80, required=False, allow_blank=True)


class ItemSerializer(serializers.ModelSerializer[Item]):
    sku = serializers.CharField(source="code", read_only=True)
    custom_fields = serializers.SerializerMethodField()

    class Meta:
        model = Item
        fields = [
            "id", "sku", "name_en", "name_bn", "description", "category", "item_type", "brand", "manufacturer",
            "base_uom", "purchase_uom", "issue_uom", "tracking_mode", "is_returnable", "shelf_life_days",
            "standard_cost", "legacy_code", "hs_code", "has_movements", "is_active", "custom_fields", "created_at",
            "updated_at",
        ]  # fmt: skip
        read_only_fields = fields

    def get_custom_fields(self, obj: Item) -> dict[str, object]:
        values = self.context.get("custom_values")
        if values is None:
            from .. import selectors

            values = selectors.custom_values_for([obj])
        return dict(values.get(obj.pk, {}))

    def to_representation(self, instance: Item) -> dict[str, object]:
        data = dict(super().to_representation(instance))
        if not self._sees_cost(instance):
            data["standard_cost"] = None
        return data

    def _sees_cost(self, item: Item) -> bool:
        """Money: for who may see stock values, and for who maintains items (D-045 (7), D-073). Without a request
        (an internal call) it is left out."""
        request = self.context.get("request")
        if request is None:
            return False
        asked: dict[uuid.UUID, bool] = self.__dict__.setdefault("_sees", {})  # once per answer, not per item
        if item.organization_id not in asked:
            asked[item.organization_id] = any(
                effective_scope(request.user, item.organization_id, code).granted
                for code in ("inventory.stock.view_value", "masterdata.item.create", "masterdata.item.edit")
            )
        return asked[item.organization_id]


class ItemInputSerializer(serializers.Serializer[None]):
    sku = serializers.CharField(max_length=40, required=False, allow_blank=True)
    name_en = serializers.CharField(max_length=200)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    category = serializers.UUIDField()
    item_type = serializers.UUIDField()
    brand = serializers.UUIDField(required=False, allow_null=True)
    manufacturer = serializers.UUIDField(required=False, allow_null=True)
    base_uom = serializers.UUIDField(required=False, allow_null=True)
    purchase_uom = serializers.UUIDField(required=False, allow_null=True)
    issue_uom = serializers.UUIDField(required=False, allow_null=True)
    tracking_mode = serializers.ChoiceField(choices=Tracking.choices, required=False)
    is_returnable = serializers.BooleanField(required=False)
    shelf_life_days = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    standard_cost = serializers.DecimalField(
        max_digits=20, decimal_places=6, min_value=0, required=False, allow_null=True
    )
    legacy_code = serializers.CharField(max_length=60, required=False, allow_blank=True, allow_null=True)
    hs_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    custom_fields = serializers.DictField(required=False)


class ItemUpdateSerializer(ItemInputSerializer):
    def get_fields(self) -> dict[str, serializers.Field]:  # the SKU never changes; everything else is optional
        fields = super().get_fields()
        fields.pop("sku")
        return fields


class CustomFieldSerializer(serializers.ModelSerializer[CustomFieldDefinition]):
    class Meta:
        model = CustomFieldDefinition
        fields = [
            "id", "entity", "item_type", "code", "label_en", "label_bn", "data_type", "choices", "ref_entity",
            "is_required", "is_unique", "is_searchable", "sort_order", "is_active", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields


class CustomFieldInputSerializer(serializers.Serializer[None]):
    entity = serializers.ChoiceField(choices=CustomEntity.choices)
    item_type = serializers.UUIDField(required=False, allow_null=True)
    code = serializers.CharField(max_length=40)
    label_en = serializers.CharField(max_length=200)
    label_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    data_type = serializers.ChoiceField(choices=FieldType.choices)
    choices = serializers.ListField(child=serializers.DictField(), required=False)
    ref_entity = serializers.ChoiceField(choices=RefEntity.choices, required=False, allow_blank=True)
    is_required = serializers.BooleanField(required=False)
    is_unique = serializers.BooleanField(required=False)
    is_searchable = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)


class CustomFieldUpdateSerializer(CustomFieldInputSerializer):
    def get_fields(self) -> dict[str, serializers.Field]:  # what a field is never changes
        fields = super().get_fields()
        for name in ("entity", "item_type", "code", "data_type", "ref_entity"):
            fields.pop(name)
        return fields


class SupplierSerializer(serializers.ModelSerializer[Supplier]):
    custom_fields = serializers.SerializerMethodField()

    class Meta:
        model = Supplier
        fields = [
            *_MASTER, "contact_person", "phone", "mobile", "email", "address", "tin", "bin_no", "rating",
            "custom_fields",
        ]  # fmt: skip
        read_only_fields = fields

    def get_custom_fields(self, obj: Supplier) -> dict[str, object]:
        values = self.context.get("custom_values")
        if values is None:
            from .. import selectors

            values = selectors.custom_values_for([obj], "SUPPLIER")
        return dict(values.get(obj.pk, {}))


class SupplierUpdateSerializer(serializers.Serializer[None]):
    name_en = serializers.CharField(max_length=200, required=False)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    contact_person = serializers.CharField(max_length=200, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    mobile = serializers.CharField(max_length=30, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    tin = serializers.CharField(max_length=30, required=False, allow_blank=True)
    bin_no = serializers.CharField(max_length=30, required=False, allow_blank=True)
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False, allow_null=True)
    custom_fields = serializers.DictField(required=False)


class SupplierInputSerializer(SupplierUpdateSerializer):
    code = serializers.CharField(max_length=40)
    name_en = serializers.CharField(max_length=200)


class PartySerializer(serializers.ModelSerializer[Party]):
    name_en = serializers.CharField(source="display_name_en", read_only=True)
    name_bn = serializers.CharField(source="display_name_bn", read_only=True)
    phone = serializers.CharField(source="display_phone", read_only=True)
    email = serializers.CharField(source="display_email", read_only=True)
    is_linked = serializers.BooleanField(read_only=True)

    class Meta:
        model = Party
        fields = [
            "id", "party_type", "user", "employee", "org_unit", "is_linked", "name_en", "name_bn", "phone", "email",
            "address", "notes", "is_active", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields


class PartyUpdateSerializer(serializers.Serializer[None]):
    name_en = serializers.CharField(max_length=200, required=False)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class PartyInputSerializer(PartyUpdateSerializer):
    party_type = serializers.ChoiceField(choices=PartyType.choices)
    user = serializers.UUIDField(required=False, allow_null=True)
    employee = serializers.UUIDField(required=False, allow_null=True)
    org_unit = serializers.UUIDField(required=False, allow_null=True)
