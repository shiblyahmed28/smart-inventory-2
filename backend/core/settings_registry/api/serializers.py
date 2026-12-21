from typing import Any

from rest_framework import serializers

from ..models import NumberSeries, TerminologyOverride

WRITABLE_LEVELS = ["SYSTEM", "ORGANIZATION", "WAREHOUSE", "ITEM"]


class SettingSerializer(serializers.Serializer[Any]):
    key = serializers.CharField()
    module = serializers.CharField()
    type = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()
    help_en = serializers.CharField()
    help_bn = serializers.CharField()
    levels = serializers.ListField(child=serializers.CharField())
    choices = serializers.ListField(child=serializers.CharField())
    minimum = serializers.IntegerField(allow_null=True)
    maximum = serializers.IntegerField(allow_null=True)
    is_secret = serializers.BooleanField()
    has_value = serializers.BooleanField()
    value = serializers.JSONField(allow_null=True)
    default = serializers.JSONField(allow_null=True)
    source = serializers.CharField()  # type: ignore[assignment]


class SettingChangeSerializer(serializers.Serializer[Any]):
    level = serializers.ChoiceField(choices=WRITABLE_LEVELS, default="ORGANIZATION")
    value = serializers.JSONField(allow_null=True)  # null removes the override


class FeatureFlagSerializer(serializers.Serializer[Any]):
    key = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()
    enabled = serializers.BooleanField()
    source = serializers.CharField()  # type: ignore[assignment]


class FeatureFlagChangeSerializer(serializers.Serializer[Any]):
    level = serializers.ChoiceField(choices=WRITABLE_LEVELS, default="ORGANIZATION")
    enabled = serializers.BooleanField(allow_null=True)  # null removes the override


class TerminologySerializer(serializers.ModelSerializer[TerminologyOverride]):
    class Meta:
        model = TerminologyOverride
        fields = ["id", "key", "text_en", "text_bn"]
        read_only_fields = ["id"]
        validators: list = []  # uniqueness per organization is the service's job (409, or reviving a removed row)


class TerminologyUpdateSerializer(serializers.ModelSerializer[TerminologyOverride]):
    class Meta:
        model = TerminologyOverride
        fields = ["id", "key", "text_en", "text_bn"]
        read_only_fields = ["id", "key"]


class NumberSeriesSerializer(serializers.ModelSerializer[NumberSeries]):
    fiscal_year = serializers.CharField(source="fiscal_year.code", read_only=True)
    pattern = serializers.CharField(max_length=100, required=False)
    warehouse = serializers.CharField(source="warehouse.code", read_only=True, default=None)

    class Meta:
        model = NumberSeries
        fields = [
            "id", "doc_type", "fiscal_year", "period", "warehouse",
            "prefix", "pattern", "reset", "digits", "next_value",
        ]  # fmt: skip
        read_only_fields = ["id", "next_value", "period"]
        validators: list = []


class NumberSeriesUpdateSerializer(NumberSeriesSerializer):
    class Meta(NumberSeriesSerializer.Meta):
        read_only_fields = ["id", "next_value", "period", "doc_type"]


class DisplaySettingsSerializer(serializers.Serializer[Any]):
    date_format = serializers.CharField()
    bangla_digits = serializers.BooleanField()
    bangla_numbers = serializers.ListField(child=serializers.CharField())
    ft_in_units = serializers.ListField(child=serializers.CharField())
