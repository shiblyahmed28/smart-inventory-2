from __future__ import annotations

from rest_framework import serializers

from core.common.api.fields import MoneyField, QuantityField

from ..models import ItemValuation


class ItemValuationSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True, default=None)
    qty = QuantityField(read_only=True)
    value = MoneyField(read_only=True)
    avg_cost = MoneyField(read_only=True, allow_null=True)

    class Meta:
        model = ItemValuation
        fields = (
            "id", "item", "item_code", "item_name_en", "item_name_bn", "warehouse", "warehouse_code", "lot_id",
            "unit_id", "method", "qty", "value", "avg_cost", "updated_at",
        )  # fmt: skip
        read_only_fields = fields
