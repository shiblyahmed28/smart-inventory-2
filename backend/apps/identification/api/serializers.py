from __future__ import annotations

from decimal import Decimal
from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .. import selectors
from ..models import (
    IdentificationPolicy,
    LabelPrintJob,
    LabelTemplate,
    PolicyLevel,
    PolicyValue,
    PrintFormat,
    ScanLine,
    ScanSession,
    Technology,
)
from ..services import printing, templates

WRITABLE = (
    "code", "name_en", "name_bn", "layout", "width_mm", "height_mm", "columns", "rows", "symbology", "language",
    "fields", "is_active",
)  # fmt: skip


class TemplateSerializer(serializers.ModelSerializer[LabelTemplate]):
    class Meta:
        model = LabelTemplate
        fields = ("id", "version", *WRITABLE)
        read_only_fields = ("id", "version")
        validators: list[Any] = []  # the code's uniqueness is the service's 409

    def get_fields(self) -> dict[str, Any]:
        found = super().get_fields()
        # a serializer cannot declare an attribute called `fields`
        found["fields"] = serializers.ListField(child=serializers.ChoiceField(choices=templates.FIELDS))
        return found


class TargetSerializer(serializers.Serializer[Any]):
    type = serializers.ChoiceField(choices=printing.TYPES)
    id = serializers.UUIDField()


class PrintSerializer(serializers.Serializer[Any]):
    template = serializers.UUIDField()
    format = serializers.ChoiceField(choices=PrintFormat.values, default=PrintFormat.PDF)
    copies = serializers.IntegerField(min_value=1, max_value=100, default=1)
    targets = TargetSerializer(many=True, allow_empty=False, max_length=printing.MAX_LABELS)  # type: ignore[call-arg]


class PreviewSerializer(serializers.Serializer[Any]):
    html = serializers.CharField()


class JobSerializer(serializers.ModelSerializer[LabelPrintJob]):
    template_code = serializers.CharField(source="template.code")
    printed_by = serializers.SerializerMethodField()

    class Meta:
        model = LabelPrintJob
        fields = ("id", "created_at", "template_code", "format", "copies", "label_count", "targets", "printed_by")

    def get_printed_by(self, job: LabelPrintJob) -> str:
        return (job.created_by.display_name or job.created_by.username) if job.created_by else ""


class ScanSerializer(serializers.Serializer[Any]):
    value = serializers.CharField(max_length=300, trim_whitespace=False)


class FoundSerializer(serializers.Serializer[Any]):
    target_type = serializers.ChoiceField(choices=("ITEM", "LOT", "UNIT", "LOCATION"))
    value = serializers.CharField()
    item_id = serializers.UUIDField(allow_null=True)
    item_code = serializers.CharField()
    item_name_en = serializers.CharField()
    item_name_bn = serializers.CharField()
    tracking_mode = serializers.CharField()
    lot_id = serializers.UUIDField(allow_null=True)
    lot_no = serializers.CharField()
    unit_id = serializers.UUIDField(allow_null=True)
    oid = serializers.CharField()
    location_id = serializers.UUIDField(allow_null=True)
    location_code = serializers.CharField()
    warehouse_id = serializers.UUIDField(allow_null=True)


class PolicySerializer(serializers.ModelSerializer[IdentificationPolicy]):
    target_label = serializers.SerializerMethodField()

    class Meta:
        model = IdentificationPolicy
        fields = ("id", "technology", "level", "target_id", "target_label", "value")

    def get_target_label(self, row: IdentificationPolicy) -> str:
        return str(self.context.get("labels", {}).get(row.target_id, ""))


class PolicySetSerializer(serializers.Serializer[Any]):
    technology = serializers.ChoiceField(choices=Technology.values)
    level = serializers.ChoiceField(choices=PolicyLevel.values)
    target_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    value = serializers.ChoiceField(choices=PolicyValue.values)

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["level"] != PolicyLevel.ORGANIZATION and not data["target_id"]:
            raise serializers.ValidationError({"target_id": "Choose what the policy is about."})
        return data


class ScanLineSerializer(serializers.ModelSerializer[ScanLine]):
    item_code = serializers.CharField(source="item.code", default="")
    item_name_en = serializers.CharField(source="item.name_en", default="")
    item_name_bn = serializers.CharField(source="item.name_bn", default="")
    oid = serializers.CharField(source="unit.oid", default="")
    location_code = serializers.CharField(source="location.full_code", default="")

    class Meta:
        model = ScanLine
        fields = (
            "id", "row_no", "value", "method", "result", "reason", "note", "item", "item_code", "item_name_en",
            "item_name_bn", "oid", "location", "location_code", "lot_no", "serial_no", "qty", "unit_cost",
        )  # fmt: skip


class SessionSerializer(serializers.ModelSerializer[ScanSession]):
    warehouse_code = serializers.CharField(source="warehouse.code")

    class Meta:
        model = ScanSession
        fields = (
            "id", "number", "direction", "state", "warehouse", "warehouse_code", "supplier", "counterparty",
            "expires_at", "document_id", "document_number", "created_at",
        )  # fmt: skip


class SessionDetailSerializer(SessionSerializer):
    lines = serializers.SerializerMethodField()

    class Meta(SessionSerializer.Meta):
        fields = (*SessionSerializer.Meta.fields, "lines")  # type: ignore[assignment]

    @extend_schema_field(ScanLineSerializer(many=True))
    def get_lines(self, row: ScanSession) -> Any:
        return ScanLineSerializer(selectors.session_lines(row), many=True).data


class SessionStartSerializer(serializers.Serializer[Any]):
    warehouse = serializers.UUIDField()
    supplier = serializers.UUIDField(required=False, allow_null=True, source="supplier_id")
    counterparty = serializers.UUIDField(required=False, allow_null=True, source="counterparty_id")


class SessionChangeSerializer(serializers.Serializer[Any]):
    supplier = serializers.UUIDField(required=False, allow_null=True, source="supplier_id")
    counterparty = serializers.UUIDField(required=False, allow_null=True, source="counterparty_id")


class RowFieldsSerializer(serializers.Serializer[Any]):
    item = serializers.UUIDField(required=False, allow_null=True, source="item_id")
    location = serializers.UUIDField(required=False, allow_null=True, source="location_id")
    lot_no = serializers.CharField(required=False, allow_blank=True, max_length=60)
    serial_no = serializers.CharField(required=False, allow_blank=True, max_length=100)
    qty = serializers.DecimalField(
        required=False, allow_null=True, max_digits=18, decimal_places=6, min_value=Decimal("0.000001")
    )
    unit_cost = serializers.DecimalField(
        required=False, allow_null=True, max_digits=20, decimal_places=6, min_value=Decimal(0)
    )


class ScanOutSerializer(serializers.Serializer[Any]):
    value = serializers.CharField(max_length=300, trim_whitespace=False)
    method = serializers.ChoiceField(choices=("MANUAL", "SCAN", "CAMERA"), default="MANUAL")


class ScanInSerializer(RowFieldsSerializer):
    value = serializers.CharField(required=False, allow_blank=True, max_length=300, trim_whitespace=False)
    method = serializers.ChoiceField(choices=("MANUAL", "SCAN", "CAMERA"), default="MANUAL")
    count = serializers.IntegerField(min_value=1, max_value=500, default=1)


class SessionPostSerializer(serializers.Serializer[Any]):
    exclude_invalid = serializers.BooleanField(default=False)


class ScanAnswerSerializer(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    duplicate = serializers.BooleanField()
    session = SessionDetailSerializer()
