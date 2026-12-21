from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from rest_framework import serializers

from core.common.api.fields import UTCDateTimeField

from .. import selectors
from ..models import Permission, Role, RoleAssignment, ScopeMode, ScopeType


class PermissionSerializer(serializers.ModelSerializer[Permission]):
    class Meta:
        model = Permission
        fields = ["code", "module", "name_en", "name_bn", "description", "alias", "is_sensitive"]


class RoleSerializer(serializers.ModelSerializer[Role]):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$", max_length=50)
    default_scope_type = serializers.ChoiceField(choices=ScopeType.choices, required=False)
    default_org_unit = serializers.UUIDField(allow_null=True, required=False)
    default_warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    permissions = serializers.ListField(child=serializers.CharField(max_length=100), required=False)
    created_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = Role
        validators: list[object] = []
        fields = [
            "id", "code", "name_en", "name_bn", "description", "is_system", "is_customized", "is_active",
            "default_scope_type", "default_org_unit", "default_warehouses", "permissions", "created_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_system", "is_customized", "is_active"]

    def to_representation(self, instance: Role) -> dict[str, Any]:
        codes = getattr(instance, "permission_codes", None)
        if codes is None:
            codes = sorted(instance.role_permissions.values_list("permission__code", flat=True))
        return {
            "id": str(instance.pk),
            "code": instance.code,
            "name_en": instance.name_en,
            "name_bn": instance.name_bn,
            "description": instance.description,
            "is_system": instance.is_system,
            "is_customized": instance.is_customized,
            "is_active": instance.is_active,
            "default_scope_type": instance.default_scope_type,
            "default_org_unit": str(instance.default_org_unit_id) if instance.default_org_unit_id else None,
            "default_warehouses": sorted(str(i) for i in selectors.role_warehouse_ids(instance)),
            "permissions": list(codes),
            "created_at": UTCDateTimeField().to_representation(instance.created_at),
        }


class RoleUpdateSerializer(RoleSerializer):
    code = serializers.CharField(read_only=True)  # type: ignore[assignment]


class RolePermissionsSerializer(serializers.Serializer):
    permissions = serializers.ListField(child=serializers.CharField(max_length=100))


class RoleAssignmentSerializer(serializers.Serializer):
    """Input for creating an assignment."""

    user = serializers.UUIDField()
    role = serializers.UUIDField()
    scope_mode = serializers.ChoiceField(choices=ScopeMode.choices, required=False)
    org_unit = serializers.UUIDField(allow_null=True, required=False)
    warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    extra_warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    excluded_warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    valid_from = serializers.DateField(allow_null=True, required=False)
    valid_to = serializers.DateField(allow_null=True, required=False)
    reason = serializers.CharField(max_length=300, allow_blank=True, required=False)


class RoleAssignmentUpdateSerializer(serializers.Serializer):
    scope_mode = serializers.ChoiceField(choices=ScopeMode.choices, required=False)
    org_unit = serializers.UUIDField(allow_null=True, required=False)
    warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    extra_warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    excluded_warehouses = serializers.ListField(child=serializers.UUIDField(), required=False)
    valid_from = serializers.DateField(allow_null=True, required=False)
    valid_to = serializers.DateField(allow_null=True, required=False)
    reason = serializers.CharField(max_length=300, allow_blank=True, required=False)


class RoleAssignmentOutSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    user = serializers.UUIDField()
    username = serializers.CharField()
    role = serializers.UUIDField()
    role_code = serializers.CharField()
    scope_mode = serializers.CharField()
    org_unit = serializers.UUIDField(allow_null=True)
    warehouses = serializers.ListField(child=serializers.DictField())
    extra_warehouses = serializers.ListField(child=serializers.DictField())
    excluded_warehouses = serializers.ListField(child=serializers.DictField())
    valid_from = serializers.DateField(allow_null=True)
    valid_to = serializers.DateField(allow_null=True)
    reason = serializers.CharField(allow_blank=True)
    granted_by = serializers.UUIDField(allow_null=True)
    is_active = serializers.BooleanField()
    revoked_at = UTCDateTimeField(allow_null=True)


def assignment_payloads(assignments: Iterable[RoleAssignment]) -> list[dict[str, Any]]:
    """Several assignments at once: the warehouse codes of all of them are read with one query, not one each."""
    rows = list(assignments)
    wanted: dict[Any, set[Any]] = {}
    for assignment in rows:
        wanted.setdefault(assignment.organization_id, set()).update(
            selectors.assignment_warehouse_ids(assignment) | selectors.assignment_excluded_ids(assignment)
        )
    codes: dict[Any, str] = {}
    for organization_id, ids in wanted.items():
        codes.update(selectors.warehouse_codes(organization_id, ids))
    return [assignment_payload(a, codes) for a in rows]


def assignment_payload(assignment: RoleAssignment, codes: Mapping[Any, str] | None = None) -> dict[str, Any]:
    """`codes` maps warehouse ids to codes when the caller already has them for many assignments."""
    ids = selectors.assignment_warehouse_ids(assignment)
    excluded = selectors.assignment_excluded_ids(assignment)
    if codes is None:
        codes = selectors.warehouse_codes(assignment.organization_id, ids | excluded)
    by_unit = assignment.scope_mode == ScopeMode.ORG_UNIT

    def listed(wanted: Iterable[Any]) -> list[dict[str, str]]:
        return [{"id": str(i), "code": codes.get(i, "")} for i in sorted(wanted, key=lambda i: codes.get(i, ""))]

    return {
        "id": assignment.pk,
        "user": assignment.user_id,
        "username": assignment.user.username,
        "role": assignment.role_id,
        "role_code": assignment.role.code,
        "scope_mode": assignment.scope_mode,
        "org_unit": assignment.org_unit_id,
        "warehouses": [] if by_unit else listed(ids),
        "extra_warehouses": listed(ids) if by_unit else [],
        "excluded_warehouses": listed(excluded),
        "valid_from": assignment.valid_from,
        "valid_to": assignment.valid_to,
        "reason": assignment.reason,
        "granted_by": assignment.granted_by_id,
        "is_active": assignment.is_active,
        "revoked_at": assignment.revoked_at,
    }
