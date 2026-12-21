"""Thin serializers: shape and type checks only. Business validation lives in `services.py`."""

from __future__ import annotations

from rest_framework import serializers

from core.common.api.fields import UTCDateTimeField

from ..models import (
    CostCentre,
    FiscalYear,
    Organization,
    OrganizationMembership,
    OrgUnit,
    OrgUnitType,
    ValuationMethod,
)


class OrganizationSerializer(serializers.ModelSerializer[Organization]):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,29}$", max_length=30)
    brand_color = serializers.CharField(max_length=7, allow_blank=True, required=False)
    valuation_method = serializers.ChoiceField(choices=ValuationMethod.choices, required=False)
    fiscal_year_start_month = serializers.IntegerField(min_value=1, max_value=12, required=False)
    created_at = UTCDateTimeField(read_only=True)
    updated_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = Organization
        validators: list[object] = []  # uniqueness is checked by the service, with bilingual messages
        fields = [
            "id", "code", "name_en", "name_bn", "legal_name", "logo_path", "brand_color", "default_language",
            "timezone", "fiscal_year_start_month", "base_currency", "valuation_method", "industry_profile",
            "is_active", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active"]


class OrganizationUpdateSerializer(OrganizationSerializer):
    """`code` is fixed after creation (it appears in numbers and integrations)."""

    code = serializers.CharField(read_only=True)  # type: ignore[assignment]


class OrgUnitSerializer(serializers.ModelSerializer[OrgUnit]):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$", max_length=30)
    type = serializers.ChoiceField(choices=OrgUnitType.choices, required=False)
    parent = serializers.UUIDField(allow_null=True, required=False)  # type: ignore[assignment]
    head_user = serializers.UUIDField(allow_null=True, required=False)
    created_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = OrgUnit
        validators: list[object] = []  # uniqueness is checked by the service, with bilingual messages
        fields = ["id", "code", "name_en", "name_bn", "type", "parent", "head_user", "is_active", "created_at"]
        read_only_fields = ["id", "is_active"]

    def to_representation(self, instance: OrgUnit) -> dict[str, object]:
        data = super().to_representation(instance)
        data["parent"] = str(instance.parent_id) if instance.parent_id else None
        data["head_user"] = str(instance.head_user_id) if instance.head_user_id else None
        return data


class OrgUnitUpdateSerializer(OrgUnitSerializer):
    code = serializers.CharField(read_only=True)  # type: ignore[assignment]
    parent = serializers.UUIDField(read_only=True)  # changes only through POST /org-units/{id}/move/


class OrgUnitMoveSerializer(serializers.Serializer[None]):
    parent = serializers.UUIDField(allow_null=True)  # type: ignore[assignment]


class OrgUnitNodeSerializer(serializers.Serializer[None]):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField(allow_blank=True)
    type = serializers.CharField()
    is_active = serializers.BooleanField()
    children = serializers.ListField(child=serializers.DictField(), help_text="Same shape, recursively.")


class CostCentreSerializer(serializers.ModelSerializer[CostCentre]):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$", max_length=30)
    org_unit = serializers.UUIDField(allow_null=True, required=False)

    class Meta:
        model = CostCentre
        validators: list[object] = []  # uniqueness is checked by the service, with bilingual messages
        fields = ["id", "code", "name_en", "name_bn", "org_unit", "is_active"]
        read_only_fields = ["id", "is_active"]

    def to_representation(self, instance: CostCentre) -> dict[str, object]:
        data = super().to_representation(instance)
        data["org_unit"] = str(instance.org_unit_id) if instance.org_unit_id else None
        return data


class CostCentreUpdateSerializer(CostCentreSerializer):
    code = serializers.CharField(read_only=True)  # type: ignore[assignment]


class FiscalYearSerializer(serializers.ModelSerializer[FiscalYear]):
    class Meta:
        model = FiscalYear
        validators: list[object] = []  # uniqueness is checked by the service, with bilingual messages
        fields = ["id", "code", "start_date", "end_date", "is_closed"]
        read_only_fields = ["id"]


class MembershipSerializer(serializers.ModelSerializer[OrganizationMembership]):
    user = serializers.UUIDField()
    username = serializers.CharField(source="user.username", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    is_default = serializers.BooleanField(required=False)
    joined_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = OrganizationMembership
        validators: list[object] = []  # uniqueness is checked by the service, with bilingual messages
        fields = ["id", "user", "username", "display_name", "is_default", "is_active", "joined_at"]
        read_only_fields = ["id", "is_active"]

    def to_representation(self, instance: OrganizationMembership) -> dict[str, object]:
        data = super().to_representation(instance)
        data["user"] = str(instance.user_id)
        return data


class MembershipUpdateSerializer(serializers.Serializer[None]):
    is_default = serializers.BooleanField(required=False)
