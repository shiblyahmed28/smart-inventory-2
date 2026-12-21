"""Serializers of the warehouses API. Output serializers are read-only; the input ones validate shape only, and the
services decide everything else (own organization, scope, status, depth, cycles, duplicates)."""

from __future__ import annotations

from typing import Any

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.masterdata import selectors as masterdata_selectors

from .. import selectors
from ..models import (
    AbcClass,
    ItemTypeWarehouseRule,
    ItemWarehousePolicy,
    Location,
    LocationLevel,
    OperationalStatus,
    Warehouse,
    WarehouseType,
)


class WarehouseSerializer(serializers.ModelSerializer[Warehouse]):
    org_unit_code = serializers.CharField(source="org_unit.code", read_only=True, default=None)
    location_count = serializers.IntegerField(read_only=True, default=0)
    custom_fields = serializers.SerializerMethodField()

    class Meta:
        model = Warehouse
        fields = [
            "id", "code", "name_en", "name_bn", "warehouse_type", "status", "is_active", "org_unit", "org_unit_code",
            "address", "latitude", "longitude", "location_count", "custom_fields", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_custom_fields(self, obj: Warehouse) -> dict[str, object]:
        values = self.context.get("custom_values")
        if values is None:
            values = masterdata_selectors.custom_values_for([obj], "WAREHOUSE")
        return dict(values.get(obj.pk, {}))


class WarehouseInputSerializer(serializers.Serializer[None]):
    code = serializers.CharField(max_length=40)
    name_en = serializers.CharField(max_length=200)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    warehouse_type = serializers.ChoiceField(choices=WarehouseType.choices, required=False)
    org_unit = serializers.UUIDField(required=False, allow_null=True)
    address = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True)
    custom_fields = serializers.DictField(required=False)


class WarehouseUpdateSerializer(WarehouseInputSerializer):
    status = serializers.ChoiceField(choices=OperationalStatus.choices, required=False)

    def get_fields(self) -> dict[str, serializers.Field]:  # the code is fixed once created
        fields = super().get_fields()
        fields.pop("code")
        return fields


class LocationSerializer(serializers.ModelSerializer[Location]):
    depth = serializers.IntegerField(read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    capacity_uom_code = serializers.CharField(source="capacity_uom.code", read_only=True, default=None)
    level_name_en = serializers.SerializerMethodField()
    level_name_bn = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = [
            "id", "warehouse", "warehouse_code", "parent", "code", "full_code", "name_en", "name_bn", "depth",
            "level_name_en", "level_name_bn", "status", "is_active", "system_type", "is_virtual", "is_pickable",
            "is_receivable", "capacity_qty", "capacity_uom", "capacity_uom_code", "capacity_weight",
            "capacity_volume", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields

    def _level(self, obj: Location) -> LocationLevel | None:
        """The level name of this row's depth, looked up once per warehouse for the whole response."""
        cache: dict[Any, dict[int, LocationLevel]] = self.__dict__.setdefault("_levels", {})
        if obj.warehouse_id not in cache:
            rows = selectors.level_rows(obj.organization_id, obj.warehouse_id)
            cache[obj.warehouse_id] = {row.depth: row for row in rows}
        return None if obj.system_type else cache[obj.warehouse_id].get(obj.depth)

    def get_level_name_en(self, obj: Location) -> str | None:
        level = self._level(obj)
        return level.name_en if level else None

    def get_level_name_bn(self, obj: Location) -> str | None:
        level = self._level(obj)
        return level.name_bn if level else None


class _Capacity(serializers.Serializer[None]):
    capacity_qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    capacity_uom = serializers.UUIDField(required=False, allow_null=True)
    capacity_weight = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    capacity_volume = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)


class LocationInputSerializer(_Capacity):
    warehouse = serializers.UUIDField()
    parent = serializers.UUIDField(required=False, allow_null=True)  # type: ignore[assignment]
    code = serializers.CharField(max_length=20)
    name_en = serializers.CharField(max_length=200, required=False, allow_blank=True)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    is_pickable = serializers.BooleanField(required=False)
    is_receivable = serializers.BooleanField(required=False)


class LocationUpdateSerializer(_Capacity):
    name_en = serializers.CharField(max_length=200, required=False)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    is_pickable = serializers.BooleanField(required=False)
    is_receivable = serializers.BooleanField(required=False)
    status = serializers.ChoiceField(choices=OperationalStatus.choices, required=False)


class LocationMoveSerializer(serializers.Serializer[None]):
    parent = serializers.UUIDField(allow_null=True)  # type: ignore[assignment]


class BulkLevelSerializer(serializers.Serializer[None]):
    """One level of a bulk request: a numbered range (`prefix` + `start`..`end`, zero-padded to `width`) or `codes`."""

    prefix = serializers.CharField(max_length=19, required=False, allow_blank=True)
    start = serializers.IntegerField(required=False)
    end = serializers.IntegerField(required=False)
    width = serializers.IntegerField(required=False, min_value=0, max_value=10)
    codes = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=2000)


class BulkLocationSerializer(serializers.Serializer[None]):
    warehouse = serializers.UUIDField()
    parent = serializers.UUIDField(required=False, allow_null=True)  # type: ignore[assignment]
    levels = serializers.ListField(child=BulkLevelSerializer(), min_length=1, max_length=10)
    skip_existing = serializers.BooleanField(required=False, default=False)
    preview = serializers.BooleanField(required=False, default=False)


class BulkResultSerializer(serializers.Serializer[None]):
    count = serializers.IntegerField()
    existing = serializers.IntegerField()
    preview = serializers.BooleanField()
    full_codes = serializers.ListField(child=serializers.CharField())


class LocationLevelSerializer(serializers.Serializer[dict[str, Any]]):
    """One level as the screen needs it. `id` and `warehouse` are null for the defaults nobody has saved yet and for an
    organization-wide level; `in_use` says that locations already sit at this depth."""

    id = serializers.UUIDField(allow_null=True)
    warehouse = serializers.UUIDField(allow_null=True)
    depth = serializers.IntegerField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField(allow_blank=True)
    in_use = serializers.BooleanField()


class LevelNameSerializer(serializers.Serializer[None]):
    name_en = serializers.CharField(max_length=60)
    name_bn = serializers.CharField(max_length=60, required=False, allow_blank=True)


class LevelsInputSerializer(serializers.Serializer[None]):
    warehouse = serializers.UUIDField(required=False, allow_null=True)
    levels = serializers.ListField(child=LevelNameSerializer(), max_length=10)


# ---------------------------------------------------------------- team, policies, rules (4.2)
class TeamRoleSerializer(serializers.Serializer[None]):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()


class TeamMemberSerializer(serializers.Serializer[None]):
    user = serializers.UUIDField()
    username = serializers.CharField()
    display_name = serializers.CharField()
    assignment = serializers.UUIDField()
    scope_mode = serializers.CharField()
    valid_from = serializers.DateField(allow_null=True)
    valid_to = serializers.DateField(allow_null=True)


class TeamGroupSerializer(serializers.Serializer[None]):
    role = TeamRoleSerializer()
    members = TeamMemberSerializer(many=True)


class ItemPolicySerializer(serializers.ModelSerializer[ItemWarehousePolicy]):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    default_location_code = serializers.CharField(source="default_location.full_code", read_only=True, default=None)

    class Meta:
        model = ItemWarehousePolicy
        fields = [
            "id", "item", "item_code", "item_name_en", "item_name_bn", "warehouse", "warehouse_code", "is_allowed",
            "min_qty", "max_qty", "reorder_point", "reorder_qty", "lead_time_days", "default_location",
            "default_location_code", "abc_class", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields


class ItemPolicyUpdateSerializer(serializers.Serializer[None]):
    is_allowed = serializers.BooleanField(required=False)
    min_qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    max_qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    reorder_point = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    reorder_qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    lead_time_days = serializers.IntegerField(min_value=0, max_value=32767, required=False, allow_null=True)
    default_location = serializers.UUIDField(required=False, allow_null=True)
    abc_class = serializers.ChoiceField(choices=AbcClass.choices, required=False, allow_blank=True)


class ItemPolicyInputSerializer(ItemPolicyUpdateSerializer):
    item = serializers.UUIDField()
    warehouse = serializers.UUIDField()


class TypeRuleSerializer(serializers.ModelSerializer[ItemTypeWarehouseRule]):
    item_type_code = serializers.CharField(source="item_type.code", read_only=True)
    item_type_name_en = serializers.CharField(source="item_type.name_en", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)

    class Meta:
        model = ItemTypeWarehouseRule
        fields = [
            "id", "item_type", "item_type_code", "item_type_name_en", "warehouse", "warehouse_code", "is_allowed",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields


class TypeRuleUpdateSerializer(serializers.Serializer[None]):
    is_allowed = serializers.BooleanField()


class TypeRuleInputSerializer(TypeRuleUpdateSerializer):
    item_type = serializers.UUIDField()
    warehouse = serializers.UUIDField()
    is_allowed = serializers.BooleanField(required=False, default=True)
