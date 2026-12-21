"""Wire forms of 5.5. Quantities and money are strings; a cost or value the caller may not see is null."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from rest_framework import serializers

from core.common.api.fields import MoneyField, QuantityField, UTCDateTimeField

from ..models import InventoryMovement, InventoryTransaction, TransactionLine, TransactionState, TransactionType


def _money(value: Decimal | None) -> str | None:
    return None if value is None else str(MoneyField(read_only=True).to_representation(value))


def _sees_value(context: Mapping[str, Any], warehouse_id: uuid.UUID) -> bool:
    allowed = context["value_warehouses"]
    return allowed is None or warehouse_id in allowed


# ---------------------------------------------------------------- query strings
class _DatesSerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)


class StockQuerySerializer(serializers.Serializer):
    item = serializers.UUIDField(required=False)
    category = serializers.UUIDField(required=False)
    warehouse = serializers.UUIDField(required=False)
    location = serializers.UUIDField(required=False)
    lot = serializers.UUIDField(required=False)
    status = serializers.UUIDField(required=False)
    status_code = serializers.CharField(required=False, max_length=40)
    pool = serializers.UUIDField(required=False)
    grade = serializers.UUIDField(required=False)
    expiry_from = serializers.DateField(required=False)
    expiry_to = serializers.DateField(required=False)
    search = serializers.CharField(required=False, max_length=100)
    include_zero = serializers.BooleanField(required=False, default=False)


class MovementQuerySerializer(_DatesSerializer):
    item = serializers.UUIDField(required=False)
    warehouse = serializers.UUIDField(required=False)
    location = serializers.UUIDField(required=False)
    lot = serializers.UUIDField(required=False)
    unit = serializers.UUIDField(required=False)
    status = serializers.UUIDField(required=False)
    pool = serializers.UUIDField(required=False)
    grade = serializers.UUIDField(required=False)
    txn = serializers.UUIDField(required=False)
    txn_type = serializers.ChoiceField(choices=TransactionType.choices, required=False)


class TransactionQuerySerializer(_DatesSerializer):
    warehouse = serializers.UUIDField(required=False)
    txn_type = serializers.ChoiceField(choices=TransactionType.choices, required=False)
    state = serializers.ChoiceField(choices=TransactionState.choices, required=False)
    number = serializers.CharField(required=False, max_length=60)
    source_doc_type = serializers.CharField(required=False, max_length=40)
    source_doc_id = serializers.UUIDField(required=False)


class BinCardQuerySerializer(_DatesSerializer):
    warehouse = serializers.UUIDField()


class ReverseSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


# ---------------------------------------------------------------- enquiry
class StockRowSerializer(serializers.Serializer):
    item = serializers.UUIDField(source="item_id")
    item_code = serializers.CharField(source="item__code")
    item_name_en = serializers.CharField(source="item__name_en")
    item_name_bn = serializers.CharField(source="item__name_bn")
    tracking_mode = serializers.CharField(source="item__tracking_mode")
    uom_code = serializers.CharField(source="item__base_uom__code")
    warehouse = serializers.UUIDField(source="warehouse_id")
    warehouse_code = serializers.CharField(source="warehouse__code")
    location = serializers.UUIDField(source="location_id")
    location_code = serializers.CharField(source="location__full_code")
    lot = serializers.UUIDField(source="lot_id", allow_null=True)
    lot_no = serializers.CharField(source="lot__lot_no", allow_null=True)
    expiry_date = serializers.DateField(source="lot__expiry_date", allow_null=True)
    status = serializers.UUIDField(source="status_id")
    status_code = serializers.CharField(source="status__code")
    pool = serializers.UUIDField(source="pool_id")
    pool_code = serializers.CharField(source="pool__code")
    grade = serializers.UUIDField(source="grade_id")
    grade_code = serializers.CharField(source="grade__code")
    on_hand = QuantityField(source="total_on_hand")
    reserved = QuantityField(source="total_reserved")
    unrestricted = QuantityField(source="state_unrestricted")
    quality_inspection = QuantityField(source="state_quality_inspection")
    blocked = QuantityField(source="state_blocked")
    returns = QuantityField(source="state_returns")
    in_transfer = QuantityField(source="state_in_transfer")
    available = serializers.SerializerMethodField()
    value = serializers.SerializerMethodField(method_name="get_worth")  # `get_value` is a method of Field

    def get_available(self, row: dict[str, Any]) -> str:
        return str(QuantityField(read_only=True).to_representation(row["state_unrestricted"]))

    def get_worth(self, row: dict[str, Any]) -> str | None:
        return _money(row["total_value"]) if _sees_value(self.context, row["warehouse_id"]) else None


class StockStatesSerializer(serializers.Serializer):
    unrestricted = QuantityField()
    reserved = QuantityField()
    quality_inspection = QuantityField()
    blocked = QuantityField()
    returns = QuantityField()
    in_transfer = QuantityField()


class StockTotalsSerializer(serializers.Serializer):
    on_hand = QuantityField()
    reserved = QuantityField()
    available = serializers.SerializerMethodField()
    value = MoneyField(allow_null=True)
    states = StockStatesSerializer()

    def get_available(self, totals: Any) -> str:
        return str(QuantityField(read_only=True).to_representation(totals.states["unrestricted"]))


class StockPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = StockRowSerializer(many=True)
    totals = StockTotalsSerializer()


class AvailableRowSerializer(serializers.Serializer):
    item = serializers.UUIDField(source="item_id")
    item_code = serializers.CharField(source="item__code")
    item_name_en = serializers.CharField(source="item__name_en")
    item_name_bn = serializers.CharField(source="item__name_bn")
    uom_code = serializers.CharField(source="item__base_uom__code")
    warehouse = serializers.UUIDField(source="warehouse_id")
    warehouse_code = serializers.CharField(source="warehouse__code")
    on_hand = QuantityField(source="total_on_hand")
    reserved = QuantityField(source="total_reserved")
    available = serializers.SerializerMethodField()

    def get_available(self, row: dict[str, Any]) -> str:
        return str(QuantityField(read_only=True).to_representation(row["total_on_hand"] - row["total_reserved"]))


# ---------------------------------------------------------------- ledger
class MovementSerializer(serializers.ModelSerializer):
    number = serializers.CharField(source="txn.number", read_only=True)
    txn_type = serializers.CharField(source="txn.txn_type", read_only=True)
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    uom_code = serializers.CharField(source="item.base_uom.code", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.full_code", read_only=True)
    status_code = serializers.CharField(source="status.code", read_only=True)
    pool_code = serializers.CharField(source="pool.code", read_only=True)
    grade_code = serializers.CharField(source="grade.code", read_only=True)
    lot_no = serializers.CharField(source="lot.lot_no", read_only=True, default=None)
    oid = serializers.CharField(source="unit.oid", read_only=True, default=None)
    qty_delta = QuantityField(read_only=True)
    unit_cost = serializers.SerializerMethodField()
    value_delta = serializers.SerializerMethodField()
    posted_at = UTCDateTimeField(read_only=True)
    posted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = InventoryMovement
        fields = (
            "id", "txn", "number", "txn_type", "item", "item_code", "item_name_en", "item_name_bn", "uom_code",
            "warehouse", "warehouse_code", "location", "location_code", "status", "status_code", "pool", "pool_code",
            "grade", "grade_code", "lot", "lot_no",
            "unit", "oid", "qty_delta", "unit_cost", "value_delta", "posted_at", "posted_by", "posted_by_name",
        )  # fmt: skip
        read_only_fields = fields

    def get_unit_cost(self, row: InventoryMovement) -> str | None:
        return _money(row.unit_cost) if _sees_value(self.context, row.warehouse_id) else None

    def get_value_delta(self, row: InventoryMovement) -> str | None:
        return _money(row.value_delta) if _sees_value(self.context, row.warehouse_id) else None

    def get_posted_by_name(self, row: InventoryMovement) -> str | None:
        return (row.posted_by.display_name or row.posted_by.username) if row.posted_by else None


class BinCardLineSerializer(serializers.Serializer):
    txn = serializers.UUIDField(source="txn_id")
    number = serializers.CharField(source="txn__number")
    txn_type = serializers.CharField(source="txn__txn_type")
    posted_at = UTCDateTimeField()
    qty_in = QuantityField()
    qty_out = QuantityField()
    balance = QuantityField()


class BinCardHeadSerializer(serializers.Serializer):
    item = serializers.UUIDField()
    item_code = serializers.CharField()
    warehouse = serializers.UUIDField()
    warehouse_code = serializers.CharField()
    uom_code = serializers.CharField()
    opening_balance = QuantityField()
    closing_balance = QuantityField()


class BinCardSerializer(BinCardHeadSerializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = BinCardLineSerializer(many=True)


# ---------------------------------------------------------------- transactions
class TransactionSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    counterparty_name_en = serializers.CharField(source="counterparty.display_name_en", read_only=True, default=None)
    counterparty_name_bn = serializers.CharField(source="counterparty.display_name_bn", read_only=True, default=None)
    reverses_number = serializers.CharField(source="reverses.number", read_only=True, default=None)
    reversed_by_number = serializers.CharField(source="reversed_by.number", read_only=True, default=None)
    posted_at = UTCDateTimeField(read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    total_value = serializers.SerializerMethodField()

    class Meta:
        model = InventoryTransaction
        fields: tuple[str, ...] = (
            "id", "number", "txn_type", "state", "warehouse", "warehouse_code", "counterparty",
            "counterparty_name_en", "counterparty_name_bn", "reason_code", "remarks", "source_doc_type",
            "source_doc_id", "reverses", "reverses_number", "reversed_by", "reversed_by_number", "posted_at",
            "posted_by", "posted_by_name", "total_value",
        )  # fmt: skip
        read_only_fields = fields

    def get_posted_by_name(self, row: InventoryTransaction) -> str | None:
        return (row.posted_by.display_name or row.posted_by.username) if row.posted_by else None

    def get_total_value(self, row: InventoryTransaction) -> str | None:
        return _money(row.total_value) if _sees_value(self.context, row.warehouse_id) else None


class LineSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    uom_code = serializers.CharField(source="uom.code", read_only=True)
    lot_no = serializers.CharField(source="lot.lot_no", read_only=True, default=None)
    oid = serializers.CharField(source="unit.oid", read_only=True, default=None)
    pool_code = serializers.CharField(source="pool.code", read_only=True)
    grade_code = serializers.CharField(source="grade.code", read_only=True)
    to_pool_code = serializers.CharField(source="to_pool.code", read_only=True, default=None)
    to_grade_code = serializers.CharField(source="to_grade.code", read_only=True, default=None)
    from_location_code = serializers.SerializerMethodField()
    to_location_code = serializers.SerializerMethodField()
    from_status_code = serializers.CharField(source="from_status.code", read_only=True, default=None)
    to_status_code = serializers.CharField(source="to_status.code", read_only=True, default=None)
    qty = QuantityField(read_only=True)
    base_qty = QuantityField(read_only=True)

    class Meta:
        model = TransactionLine
        fields = (
            "id", "line_no", "item", "item_code", "item_name_en", "item_name_bn", "qty", "uom", "uom_code",
            "base_qty", "lot", "lot_no", "unit", "oid", "from_location", "from_location_code", "to_location",
            "to_location_code", "from_status", "from_status_code", "to_status", "to_status_code", "pool",
            "pool_code", "grade", "grade_code", "to_pool", "to_pool_code", "to_grade",
            "to_grade_code", "remarks",
            "cascaded",
        )  # fmt: skip
        read_only_fields = fields

    def _code(self, location: Any) -> str | None:
        """The code of a place, unless it is in a warehouse the caller may not see."""
        visible = self.context["visible"]
        if location is None or (visible is not None and location.warehouse_id not in visible):
            return None
        return str(location.full_code)

    def get_from_location_code(self, line: TransactionLine) -> str | None:
        return self._code(line.from_location)

    def get_to_location_code(self, line: TransactionLine) -> str | None:
        return self._code(line.to_location)


class TransactionDetailSerializer(TransactionSerializer):
    lines = serializers.SerializerMethodField()
    movements = serializers.SerializerMethodField()

    class Meta(TransactionSerializer.Meta):
        fields = (*TransactionSerializer.Meta.fields, "lines", "movements")
        read_only_fields = fields

    def get_lines(self, row: InventoryTransaction) -> list[dict[str, Any]]:
        return list(LineSerializer(self.context["lines"], many=True, context=self.context).data)

    def get_movements(self, row: InventoryTransaction) -> list[dict[str, Any]]:
        return list(MovementSerializer(self.context["movements"], many=True, context=self.context).data)


class OpeningLineSerializer(serializers.Serializer[dict[str, object]]):
    item = serializers.UUIDField()
    location = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)
    uom = serializers.UUIDField(required=False, allow_null=True)
    unit_cost = serializers.DecimalField(max_digits=20, decimal_places=6, required=False, allow_null=True)
    lot = serializers.UUIDField(required=False, allow_null=True)
    lot_no = serializers.CharField(required=False, allow_blank=True, max_length=60)
    mfg_date = serializers.DateField(required=False, allow_null=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    serial_no = serializers.CharField(required=False, allow_blank=True, max_length=100)
    pool = serializers.UUIDField(required=False, allow_null=True)
    grade = serializers.UUIDField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class OpeningStockSerializer(serializers.Serializer[dict[str, object]]):
    warehouse = serializers.UUIDField()
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)
    lines = serializers.ListField(child=OpeningLineSerializer(), allow_empty=False, max_length=500)
