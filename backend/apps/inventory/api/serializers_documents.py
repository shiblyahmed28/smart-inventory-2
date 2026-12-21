"""Wire forms of the stock documents (6.2). Quantities and money are strings. A draft's unit costs are what its
editor typed, so they show to whoever may post that kind of document; a posted value needs `view_value`."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from core.common.api.fields import UTCDateTimeField

from .. import selectors
from ..models import DocumentState, LineDirection, StockDocument, StockDocumentLine, TransactionState
from .serializers_stock import _money, _sees_value


class DocumentQuerySerializer(serializers.Serializer):
    warehouse = serializers.UUIDField(required=False)
    state = serializers.ChoiceField(choices=DocumentState.choices, required=False)
    number = serializers.CharField(required=False, max_length=60)
    counterparty = serializers.UUIDField(required=False)
    supplier = serializers.UUIDField(required=False)
    search = serializers.CharField(required=False, max_length=100)


class DocumentLineInputSerializer(serializers.Serializer[dict[str, object]]):
    item = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)
    uom = serializers.UUIDField(required=False, allow_null=True)
    location = serializers.UUIDField(required=False, allow_null=True)
    status = serializers.UUIDField(required=False, allow_null=True)
    to_status = serializers.UUIDField(required=False, allow_null=True)
    pool = serializers.UUIDField(required=False, allow_null=True)
    grade = serializers.UUIDField(required=False, allow_null=True)
    to_pool = serializers.UUIDField(required=False, allow_null=True)
    to_grade = serializers.UUIDField(required=False, allow_null=True)
    direction = serializers.ChoiceField(choices=["IN", "OUT"], required=False)
    lot = serializers.UUIDField(required=False, allow_null=True)
    lot_no = serializers.CharField(required=False, allow_blank=True, max_length=60)
    mfg_date = serializers.DateField(required=False, allow_null=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    unit = serializers.UUIDField(required=False, allow_null=True)
    serial_no = serializers.CharField(required=False, allow_blank=True, max_length=100)
    unit_cost = serializers.DecimalField(max_digits=20, decimal_places=6, required=False, allow_null=True, min_value=0)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=500)
    identification_method = serializers.ChoiceField(choices=["MANUAL", "SCAN", "CAMERA"], required=False)
    scanned_values = serializers.ListField(child=serializers.CharField(max_length=300), required=False, max_length=500)

    def validate_qty(self, value: Any) -> Any:
        if value <= 0:
            raise serializers.ValidationError("The quantity is above zero.")
        return value


class DocumentSerializerIn(serializers.Serializer[dict[str, object]]):
    warehouse = serializers.UUIDField()
    supplier = serializers.UUIDField(required=False, allow_null=True)
    counterparty = serializers.UUIDField(required=False, allow_null=True)
    reason_code = serializers.CharField(required=False, allow_blank=True, max_length=40)
    reference_no = serializers.CharField(required=False, allow_blank=True, max_length=80)
    purpose = serializers.CharField(required=False, allow_blank=True, max_length=300)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    lines = serializers.ListField(child=DocumentLineInputSerializer(), allow_empty=False, max_length=500)


class DocumentChangeSerializer(DocumentSerializerIn):
    """PATCH: what is given changes; `lines` replaces all lines. The warehouse of a document never changes."""

    warehouse = None  # type: ignore[assignment]
    lines = serializers.ListField(
        child=DocumentLineInputSerializer(), allow_empty=False, max_length=500, required=False
    )


class DocumentListSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    supplier_name_en = serializers.CharField(source="supplier.name_en", read_only=True, default=None)
    supplier_name_bn = serializers.CharField(source="supplier.name_bn", read_only=True, default=None)
    counterparty_name_en = serializers.CharField(source="counterparty.display_name_en", read_only=True, default=None)
    counterparty_name_bn = serializers.CharField(source="counterparty.display_name_bn", read_only=True, default=None)
    transaction_state = serializers.CharField(source="transaction.state", read_only=True, default=None)
    reversed = serializers.SerializerMethodField()
    total_value = serializers.SerializerMethodField()
    created_at = UTCDateTimeField(read_only=True)
    created_by_name = serializers.SerializerMethodField()
    posted_at = UTCDateTimeField(source="transaction.posted_at", read_only=True, default=None)

    class Meta:
        model = StockDocument
        fields = (
            "id", "kind", "state", "number", "warehouse", "warehouse_code", "supplier", "supplier_name_en",
            "supplier_name_bn", "counterparty", "counterparty_name_en", "counterparty_name_bn", "reason_code",
            "reference_no", "purpose", "remarks", "transaction", "transaction_state", "reversed", "total_value",
            "version",            "created_at", "created_by", "created_by_name", "posted_at",
        )  # fmt: skip
        read_only_fields = fields

    def get_reversed(self, row: StockDocument) -> bool:
        return row.transaction is not None and row.transaction.state == TransactionState.REVERSED

    def get_total_value(self, row: StockDocument) -> str | None:
        if row.transaction is None or not _sees_value(self.context, row.warehouse_id):
            return None
        return _money(row.transaction.total_value)

    def get_created_by_name(self, row: StockDocument) -> str | None:
        return (row.created_by.display_name or row.created_by.username) if row.created_by else None


class DocumentLineSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    tracking_mode = serializers.CharField(source="item.tracking_mode", read_only=True)
    uom_code = serializers.CharField(source="uom.code", read_only=True)
    location_code = serializers.CharField(source="location.full_code", read_only=True, default=None)
    status_code = serializers.CharField(source="status.code", read_only=True, default=None)
    lot_number = serializers.SerializerMethodField()
    oid = serializers.CharField(source="unit.oid", read_only=True, default=None)
    to_status_code = serializers.CharField(source="to_status.code", read_only=True, default=None)
    pool_code = serializers.CharField(source="pool.code", read_only=True)
    grade_code = serializers.CharField(source="grade.code", read_only=True)
    to_pool_code = serializers.CharField(source="to_pool.code", read_only=True, default=None)
    to_grade_code = serializers.CharField(source="to_grade.code", read_only=True, default=None)
    unit_cost = serializers.SerializerMethodField()
    available = serializers.SerializerMethodField()
    waiting = serializers.SerializerMethodField()

    class Meta:
        model = StockDocumentLine
        fields = (
            "id", "line_no", "item", "item_code", "item_name_en", "item_name_bn", "tracking_mode", "qty", "uom",
            "uom_code", "location", "location_code", "status", "status_code", "to_status",
            "to_status_code", "pool", "pool_code", "grade", "grade_code", "to_pool", "to_pool_code", "to_grade",
            "to_grade_code", "direction", "lot", "lot_no", "lot_number",
            "mfg_date", "expiry_date", "unit", "oid", "serial_no", "unit_cost", "available", "waiting", "remarks",
            "identification_method", "scanned_values",
        )  # fmt: skip
        read_only_fields = fields

    def get_lot_number(self, row: StockDocumentLine) -> str:
        return row.lot.lot_no if row.lot else row.lot_no

    def get_unit_cost(self, row: StockDocumentLine) -> str | None:
        return _money(row.unit_cost) if self.context["sees_cost"] else None

    def get_available(self, row: StockDocumentLine) -> str | None:
        """A hint for a draft issue: what the picked location can give, in the item's base unit."""
        if not self.context["hints"] or row.direction == LineDirection.IN or row.location_id is None:
            return None
        return f"{selectors.line_available(row):.6f}"

    def get_waiting(self, row: StockDocumentLine) -> str | None:
        """Of a posted return: what still waits for inspection, in the item's base unit."""
        left = self.context["waiting"].get(row.pk)
        return None if left is None else f"{left:.6f}"


class InspectionLineSerializer(serializers.Serializer[dict[str, object]]):
    line = serializers.UUIDField()
    decision = serializers.ChoiceField(choices=["AVAILABLE", "DAMAGED", "SCRAP_PENDING"])
    qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)


class InspectionSerializer(serializers.Serializer[dict[str, object]]):
    lines = serializers.ListField(child=InspectionLineSerializer(), allow_empty=False, max_length=500)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class DocumentDetailSerializer(DocumentListSerializer):
    lines = serializers.SerializerMethodField()
    warnings = serializers.SerializerMethodField()

    class Meta(DocumentListSerializer.Meta):
        fields = (*DocumentListSerializer.Meta.fields, "lines", "warnings")  # type: ignore[assignment]
        read_only_fields = fields  # type: ignore[assignment]

    def get_lines(self, row: StockDocument) -> list[dict[str, Any]]:
        rows = selectors.document_lines(row)
        return list(DocumentLineSerializer(rows, many=True, context=self.context).data)

    def get_warnings(self, row: StockDocument) -> list[str]:
        return list(self.context.get("warnings", ()))
