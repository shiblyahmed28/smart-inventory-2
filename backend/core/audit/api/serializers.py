from rest_framework import serializers

from ..models import ApiSession, AuditLog, LoginEvent


class AuditLogSerializer(serializers.ModelSerializer[AuditLog]):
    class Meta:
        model = AuditLog
        fields = [
            "id", "organization", "org_unit_id", "actor", "actor_type", "action", "object_type", "object_id",
            "object_repr", "changes", "ip", "user_agent", "request_id", "at",
        ]  # fmt: skip
        read_only_fields = fields


class LoginEventSerializer(serializers.ModelSerializer[LoginEvent]):
    class Meta:
        model = LoginEvent
        fields = [
            "id", "user", "username_attempted", "event_type", "ip", "user_agent", "browser", "os", "device",
            "geo_country", "geo_city", "at",
        ]  # fmt: skip
        read_only_fields = fields


class ApiSessionSerializer(serializers.ModelSerializer[ApiSession]):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ApiSession
        fields = [
            "id", "user", "username", "started_at", "last_seen_at", "ip", "user_agent", "ended_at", "end_reason",
        ]  # fmt: skip
        read_only_fields = fields
