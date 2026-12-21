from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.masterdata.models import PartyType


class FilterSerializer(serializers.Serializer[dict[str, Any]]):
    """The query of one widget. `warehouse` may be repeated."""

    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    warehouses = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=200)
    category = serializers.UUIDField(required=False)


class PlacedSerializer(serializers.Serializer[dict[str, Any]]):
    code = serializers.CharField(max_length=40)
    x = serializers.IntegerField(min_value=0, max_value=11)
    y = serializers.IntegerField(min_value=0, max_value=500)
    w = serializers.IntegerField(min_value=1, max_value=12)
    h = serializers.IntegerField(min_value=1, max_value=20)
    hidden = serializers.BooleanField(default=False)


class SavedFiltersSerializer(serializers.Serializer[dict[str, Any]]):
    days = serializers.IntegerField(required=False, min_value=1, max_value=1098)
    warehouses = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=200)
    category = serializers.UUIDField(required=False, allow_null=True)


class LayoutSerializer(serializers.Serializer[dict[str, Any]]):
    layout = serializers.ListField(child=PlacedSerializer(), max_length=100)
    filters = SavedFiltersSerializer(required=False)


class RoleLayoutSerializer(LayoutSerializer):
    role = serializers.UUIDField()


def plain(filters: dict[str, Any]) -> dict[str, Any]:
    """Saved filters as JSON can hold them."""
    kept = dict(filters)
    if "warehouses" in kept:
        kept["warehouses"] = [str(x) for x in kept["warehouses"]]
    if kept.get("category"):
        kept["category"] = str(kept["category"])
    return kept


class ReportFiltersSerializer(serializers.Serializer):
    warehouses = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=200)
    category = serializers.UUIDField(required=False, allow_null=True)
    item = serializers.UUIDField(required=False, allow_null=True)
    date_from = serializers.DateField(required=False, allow_null=True)
    date_to = serializers.DateField(required=False, allow_null=True)
    days = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=3660)
    search = serializers.CharField(required=False, allow_blank=True, max_length=100)
    receiver_type = serializers.ChoiceField(choices=PartyType.values, required=False, allow_blank=True)
    department = serializers.CharField(required=False, allow_blank=True, max_length=100)
    purpose = serializers.CharField(required=False, allow_blank=True, max_length=100)


class ReportRequestSerializer(serializers.Serializer):
    """What is asked of a report: which columns, combined or by warehouse, and the filters."""

    columns = serializers.ListField(child=serializers.CharField(max_length=60), required=False, max_length=60)
    mode = serializers.ChoiceField(choices=("separate", "combined"), required=False, default="separate")
    filters = ReportFiltersSerializer(required=False, default=dict)


class ReportExportSerializer(ReportRequestSerializer):
    format = serializers.ChoiceField(choices=("pdf", "xlsx", "csv"))
    language = serializers.ChoiceField(choices=("en", "bn"), required=False, default="en")


class SavedReportSerializer(ReportRequestSerializer):
    report = serializers.CharField(max_length=60)
    name = serializers.CharField(max_length=120)


class ReportAccessSerializer(serializers.Serializer):
    role = serializers.UUIDField()
    actions = serializers.ListField(
        child=serializers.ChoiceField(choices=("view", "export_pdf", "export_xlsx", "export_csv")), allow_empty=True
    )


class ReportExecutionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    report = serializers.CharField(source="report_code")
    format = serializers.CharField()
    language = serializers.CharField()
    status = serializers.CharField()
    row_count = serializers.IntegerField()
    file_name = serializers.CharField()
    failure = serializers.CharField()
    kept = serializers.SerializerMethodField(help_text="A file is kept and can be downloaded again.")
    params = serializers.JSONField()
    created_at = serializers.DateTimeField()
    finished_at = serializers.DateTimeField(allow_null=True)

    def get_kept(self, execution: Any) -> bool:
        return bool(execution.file)


class SavedReportOutputSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    report = serializers.CharField(source="report_code")
    name = serializers.CharField()
    params = serializers.JSONField()


class SnapshotLinesQuerySerializer(serializers.Serializer):
    warehouse = serializers.UUIDField(required=False)


class SnapshotStatementQuerySerializer(serializers.Serializer):
    # not `format`: DRF keeps that name for choosing a renderer
    file = serializers.ChoiceField(choices=["pdf", "xlsx"], default="pdf")
    language = serializers.ChoiceField(choices=["en", "bn"], default="en")


class SearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=80)
