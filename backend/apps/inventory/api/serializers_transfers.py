"""Wire forms of transfers and reservations (6.5). Quantities are strings."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from core.common.api.fields import UTCDateTimeField

from .. import selectors
from ..models import ReorderState, ReservationState, StockReservation, StockTransfer, StockTransferLine, TransferState


class TransferQuerySerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=TransferState.choices, required=False)
    source_warehouse = serializers.UUIDField(required=False)
    destination_warehouse = serializers.UUIDField(required=False)
    search = serializers.CharField(required=False, max_length=100)


class TransferLineInputSerializer(serializers.Serializer[dict[str, object]]):
    item = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)
    uom = serializers.UUIDField(required=False, allow_null=True)
    from_location = serializers.UUIDField()
    lot = serializers.UUIDField(required=False, allow_null=True)
    unit = serializers.UUIDField(required=False, allow_null=True)
    pool = serializers.UUIDField(required=False, allow_null=True)
    grade = serializers.UUIDField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=500)
    identification_method = serializers.ChoiceField(choices=["MANUAL", "SCAN", "CAMERA"], required=False)
    scanned_values = serializers.ListField(child=serializers.CharField(max_length=300), required=False, max_length=500)


class TransferInputSerializer(serializers.Serializer[dict[str, object]]):
    source_warehouse = serializers.UUIDField()
    destination_warehouse = serializers.UUIDField()
    reference_no = serializers.CharField(required=False, allow_blank=True, max_length=80)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    lines = serializers.ListField(child=TransferLineInputSerializer(), allow_empty=False, max_length=500)


class TransferChangeSerializer(serializers.Serializer[dict[str, object]]):
    reference_no = serializers.CharField(required=False, allow_blank=True, max_length=80)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    lines = serializers.ListField(
        child=TransferLineInputSerializer(), allow_empty=False, max_length=500, required=False
    )


class PartSerializer(serializers.Serializer[dict[str, object]]):
    line = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)
    location = serializers.UUIDField(required=False, allow_null=True)
    status = serializers.ChoiceField(choices=["AVAILABLE", "DAMAGED"], required=False)


class ReceiveSerializer(serializers.Serializer[dict[str, object]]):
    lines = serializers.ListField(child=PartSerializer(), required=False, max_length=500)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class ResolveSerializer(ReceiveSerializer):
    action = serializers.ChoiceField(choices=["WRITE_OFF", "RETURN"])
    reason_code = serializers.CharField(required=False, allow_blank=True, max_length=40)


class TransferSerializer(serializers.ModelSerializer):
    source_warehouse_code = serializers.CharField(source="source_warehouse.code", read_only=True)
    destination_warehouse_code = serializers.CharField(source="destination_warehouse.code", read_only=True)
    created_at = UTCDateTimeField(read_only=True)
    approved_at = UTCDateTimeField(read_only=True)
    dispatched_at = UTCDateTimeField(read_only=True)
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockTransfer
        fields = (
            "id", "number", "state", "source_warehouse", "source_warehouse_code", "destination_warehouse",
            "destination_warehouse_code", "reference_no", "remarks", "version", "created_at", "created_by_name",
            "approved_at", "approved_by_name", "dispatched_at",
        )  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, row: StockTransfer) -> str | None:
        return (row.created_by.display_name or row.created_by.username) if row.created_by else None

    def get_approved_by_name(self, row: StockTransfer) -> str | None:
        return (row.approved_by.display_name or row.approved_by.username) if row.approved_by else None


class TransferLineSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    uom_code = serializers.CharField(source="uom.code", read_only=True)
    from_location_code = serializers.CharField(source="from_location.full_code", read_only=True)
    pool_code = serializers.CharField(source="pool.code", read_only=True)
    grade_code = serializers.CharField(source="grade.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_no", read_only=True, default="")
    oid = serializers.CharField(source="unit.oid", read_only=True, default=None)
    dispatched = serializers.SerializerMethodField()
    received = serializers.SerializerMethodField()
    returned = serializers.SerializerMethodField()
    written_off = serializers.SerializerMethodField()
    outstanding = serializers.SerializerMethodField()

    class Meta:
        model = StockTransferLine
        fields = (
            "id", "line_no", "item", "item_code", "item_name_en", "item_name_bn", "qty", "uom", "uom_code",
            "base_qty", "from_location", "from_location_code", "pool", "pool_code", "grade", "grade_code", "lot",
            "lot_number", "unit", "oid", "remarks",
            "identification_method", "scanned_values",
            "dispatched", "received", "returned", "written_off", "outstanding",
        )  # fmt: skip
        read_only_fields = fields

    def _total(self, row: StockTransferLine, kind: str) -> str:
        totals = self.context["totals"].get(row.pk)
        return f"{totals[kind] if totals else Decimal(0):.6f}"

    def get_dispatched(self, row: StockTransferLine) -> str:
        return self._total(row, "DISPATCH")

    def get_received(self, row: StockTransferLine) -> str:
        return self._total(row, "RECEIVE")

    def get_returned(self, row: StockTransferLine) -> str:
        return self._total(row, "RETURN")

    def get_written_off(self, row: StockTransferLine) -> str:
        return self._total(row, "WRITE_OFF")

    def get_outstanding(self, row: StockTransferLine) -> str:
        return f"{selectors.outstanding(self.context['totals'].get(row.pk)):.6f}"


class TransferDetailSerializer(TransferSerializer):
    lines = serializers.SerializerMethodField()
    history = serializers.SerializerMethodField()
    warnings = serializers.SerializerMethodField()

    class Meta(TransferSerializer.Meta):
        fields = (*TransferSerializer.Meta.fields, "lines", "history", "warnings")  # type: ignore[assignment]
        read_only_fields = fields  # type: ignore[assignment]

    def get_lines(self, row: StockTransfer) -> list[dict[str, Any]]:
        context = {**self.context, "totals": selectors.transfer_totals(row)}
        return list(TransferLineSerializer(selectors.transfer_lines(row), many=True, context=context).data)

    def get_history(self, row: StockTransfer) -> list[dict[str, Any]]:
        """The postings of this transfer, oldest first; a reversed one says so."""
        seen: dict[Any, dict[str, Any]] = {}
        for event in selectors.transfer_events(row):
            seen.setdefault(
                event.transaction_id,
                {
                    "transaction": str(event.transaction_id),
                    "number": event.transaction.number,
                    "kind": event.kind,
                    "state": event.transaction.state,
                    "posted_at": UTCDateTimeField().to_representation(event.transaction.posted_at),  # type: ignore[arg-type]
                },
            )
        return list(seen.values())

    def get_warnings(self, row: StockTransfer) -> list[str]:
        return list(self.context.get("warnings", ()))


class DestinationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()


class InTransitSerializer(serializers.Serializer):
    transfer = serializers.UUIDField(source="transfer.pk")
    number = serializers.CharField(source="transfer.number")
    source_warehouse_code = serializers.CharField(source="transfer.source_warehouse.code")
    destination_warehouse_code = serializers.CharField(source="transfer.destination_warehouse.code")
    dispatched_at = UTCDateTimeField(source="transfer.dispatched_at")
    item = serializers.UUIDField(source="line.item_id")
    item_code = serializers.CharField(source="line.item.code")
    item_name_en = serializers.CharField(source="line.item.name_en")
    item_name_bn = serializers.CharField(source="line.item.name_bn")
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)
    uom_code = serializers.CharField(source="line.uom.code")


class ReservationQuerySerializer(serializers.Serializer):
    warehouse = serializers.UUIDField(required=False)
    item = serializers.UUIDField(required=False)
    state = serializers.ChoiceField(choices=ReservationState.choices, required=False)


class ReservationInputSerializer(serializers.Serializer[dict[str, object]]):
    location = serializers.UUIDField()
    item = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)
    lot = serializers.UUIDField(required=False, allow_null=True)
    unit = serializers.UUIDField(required=False, allow_null=True)
    pool = serializers.UUIDField(required=False, allow_null=True)
    grade = serializers.UUIDField(required=False, allow_null=True)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=500)


class ReservationSerializer(serializers.ModelSerializer):
    """`qty` and `used` are in the item's base unit."""

    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.full_code", read_only=True)
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name_en = serializers.CharField(source="item.name_en", read_only=True)
    item_name_bn = serializers.CharField(source="item.name_bn", read_only=True)
    uom_code = serializers.CharField(source="item.base_uom.code", read_only=True)
    pool_code = serializers.CharField(source="pool.code", read_only=True)
    grade_code = serializers.CharField(source="grade.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_no", read_only=True, default="")
    oid = serializers.CharField(source="unit.oid", read_only=True, default=None)
    status_code = serializers.CharField(source="status.code", read_only=True)
    expires_at = UTCDateTimeField(read_only=True)
    created_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = StockReservation
        fields = (
            "id", "warehouse", "warehouse_code", "location", "location_code", "item", "item_code", "item_name_en",
            "item_name_bn", "uom_code", "pool", "pool_code", "grade", "grade_code", "lot", "lot_number", "unit", "oid",
            "status_code", "qty", "used", "state",
            "source_doc_type", "source_doc_id", "expires_at", "remarks", "created_at",
        )  # fmt: skip
        read_only_fields = fields


class ReorderEventSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    item = serializers.UUIDField(source="item_id")
    item_code = serializers.CharField(source="item.code")
    item_name_en = serializers.CharField(source="item.name_en")
    item_name_bn = serializers.CharField(source="item.name_bn")
    uom_code = serializers.CharField(source="item.base_uom.code")
    warehouse = serializers.UUIDField(source="warehouse_id")
    warehouse_code = serializers.CharField(source="warehouse.code")
    state = serializers.ChoiceField(choices=ReorderState.choices)
    available_at_trigger = serializers.DecimalField(max_digits=18, decimal_places=6)
    reorder_point = serializers.DecimalField(max_digits=18, decimal_places=6)
    reorder_qty = serializers.DecimalField(max_digits=18, decimal_places=6, allow_null=True)
    created_at = UTCDateTimeField()
    acknowledged_at = UTCDateTimeField(allow_null=True)
    acknowledged_by_name = serializers.CharField(source="acknowledged_by.display_name", default=None, allow_null=True)
    resolved_at = UTCDateTimeField(allow_null=True)


class ReorderQuerySerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=ReorderState.choices, required=False)
    warehouse = serializers.UUIDField(required=False)
    item = serializers.UUIDField(required=False)
