from __future__ import annotations

from rest_framework import serializers

from core.common.api.fields import MoneyField, QuantityField, UTCDateTimeField

from ..models import (
    IdentifierTarget,
    IdentifierTechnology,
    InventoryIdentifier,
    InventoryLot,
    InventoryMovement,
    InventoryUnit,
)


class LotSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)

    class Meta:
        model = InventoryLot
        fields = (
            "id", "item", "item_code", "item_name_en", "item_name_bn", "lot_no", "mfg_date", "expiry_date", "supplier",
            "received_txn", "attributes", "created_at", "updated_at",
        )  # fmt: skip
        read_only_fields = fields


class LotQuerySerializer(serializers.Serializer):
    """The expiry range of the lot list; a lot with no expiry date is in neither side of a range."""

    expiry_from = serializers.DateField(required=False)
    expiry_to = serializers.DateField(required=False)


class LotUpdateSerializer(serializers.Serializer):
    lot_no = serializers.CharField(max_length=60)
    mfg_date = serializers.DateField(required=False, allow_null=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    supplier = serializers.UUIDField(required=False, allow_null=True)
    attributes = serializers.DictField(required=False)


class LotCreateSerializer(LotUpdateSerializer):
    item = serializers.UUIDField()


class UnitSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    lot_no = serializers.CharField(source="lot.lot_no", read_only=True, default=None)
    parent_oid = serializers.CharField(source="parent_unit.oid", read_only=True, default=None)
    status_code = serializers.CharField(source="status.code", read_only=True)
    warehouse_code = serializers.CharField(source="current_warehouse.code", read_only=True)
    location_code = serializers.CharField(source="current_location.full_code", read_only=True, default=None)
    in_stock = serializers.SerializerMethodField()
    acquired_cost = serializers.SerializerMethodField()

    class Meta:
        model = InventoryUnit
        fields = (
            "id", "oid", "item", "item_code", "item_name_en", "item_name_bn", "lot", "lot_no", "serial_no",
            "parent_unit", "parent_oid", "status", "status_code", "current_warehouse", "warehouse_code",
            "current_location", "location_code", "in_stock", "custodian_party", "last_detected_location",
            "last_detected_at", "last_detection_source", "detection_confidence", "acquired_cost", "created_at",
        )  # fmt: skip
        read_only_fields = fields

    def get_in_stock(self, unit: InventoryUnit) -> bool:
        return unit.current_location_id is not None

    def get_acquired_cost(self, unit: InventoryUnit) -> str | None:
        """null without `inventory.stock.view_value` for the unit's warehouse."""
        scope = self.context.get("value_scope")
        if unit.acquired_cost is None or scope is None or not scope.granted:
            return None
        if not scope.everything and unit.current_warehouse_id not in scope.warehouse_ids:
            return None
        return str(MoneyField(read_only=True).to_representation(unit.acquired_cost))


class AttachSerializer(serializers.Serializer):
    parent = serializers.UUIDField()  # type: ignore[assignment]  # shadows Field.parent by name only


class UnitMovementSerializer(serializers.ModelSerializer):
    number = serializers.CharField(source="txn.number", read_only=True)
    txn_type = serializers.CharField(source="txn.txn_type", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.full_code", read_only=True)
    status_code = serializers.CharField(source="status.code", read_only=True)
    qty_delta = QuantityField(read_only=True)
    posted_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = InventoryMovement
        fields = (
            "id", "txn", "number", "txn_type", "warehouse", "warehouse_code", "location", "location_code", "status",
            "status_code", "qty_delta", "posted_at",
        )  # fmt: skip
        read_only_fields = fields


class IdentifierSerializer(serializers.ModelSerializer):
    class Meta:
        model = InventoryIdentifier
        fields = (
            "id", "target_type", "target_id", "technology", "value", "symbology", "is_primary", "is_internal",
            "is_active", "created_at",
        )  # fmt: skip
        read_only_fields = fields


class IdentifierCreateSerializer(serializers.Serializer):
    target_type = serializers.ChoiceField(choices=IdentifierTarget.choices)
    target_id = serializers.UUIDField()
    technology = serializers.ChoiceField(choices=IdentifierTechnology.choices)
    value = serializers.CharField(max_length=200)
    symbology = serializers.CharField(max_length=30, required=False, allow_blank=True)
    is_primary = serializers.BooleanField(required=False, default=False)
