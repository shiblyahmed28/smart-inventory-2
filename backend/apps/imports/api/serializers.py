"""Serializers of the imports API. Input checks shape only; the services decide the rest."""

from __future__ import annotations

from rest_framework import serializers

from ..models import ImportEntity, ImportJob, ImportJobRow, ImportMode, RowOutcome


class ImportJobSerializer(serializers.ModelSerializer[ImportJob]):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ImportJob
        fields = [
            "id", "entity", "mode", "status", "file_name", "file_hash", "columns", "row_count", "created_count",
            "updated_count", "unchanged_count", "error_count", "warnings", "failure", "validated_at", "committed_at",
            "created_at", "updated_at", "created_by_name",
        ]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: ImportJob) -> str:
        user = obj.created_by
        return (user.display_name or user.username) if user else ""


class ImportRowSerializer(serializers.ModelSerializer[ImportJobRow]):
    class Meta:
        model = ImportJobRow
        fields = ["id", "row_number", "data", "outcome", "errors", "record_id"]
        read_only_fields = fields


class ImportUploadSerializer(serializers.Serializer[dict[str, object]]):
    entity = serializers.ChoiceField(choices=ImportEntity.choices)
    mode = serializers.ChoiceField(choices=ImportMode.choices, default=ImportMode.ALL_OR_NOTHING)
    file = serializers.FileField()


class RowQuerySerializer(serializers.Serializer[dict[str, object]]):
    outcome = serializers.ChoiceField(choices=RowOutcome.choices, required=False)


class EntitySerializer(serializers.Serializer[dict[str, object]]):
    key = serializers.CharField()
    label_en = serializers.CharField()
    label_bn = serializers.CharField()
    can_export = serializers.BooleanField()
    columns = serializers.ListField(child=serializers.DictField())
