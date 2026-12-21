from typing import Any

from rest_framework import serializers

from ..models import (
    Channel,
    Language,
    Notification,
    NotificationDelivery,
    NotificationRule,
    NotificationTemplate,
    Security,
)


class NotificationSerializer(serializers.ModelSerializer[Notification]):
    class Meta:
        model = Notification
        fields = ["id", "event_type", "title", "body", "link", "read_at", "created_at"]
        read_only_fields = fields


class UnreadCountSerializer(serializers.Serializer[Any]):
    count = serializers.IntegerField()


class EventTypeSerializer(serializers.Serializer[Any]):
    code = serializers.CharField()
    module = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()
    subject_only = serializers.BooleanField()
    variables = serializers.ListField(child=serializers.CharField())
    templates = serializers.DictField()


class RuleSerializer(serializers.ModelSerializer[NotificationRule]):
    channels = serializers.ListField(child=serializers.ChoiceField(choices=Channel.choices), allow_empty=False)
    recipients = serializers.DictField()
    throttle_minutes = serializers.IntegerField(min_value=0, max_value=60 * 24 * 30, required=False)

    class Meta:
        model = NotificationRule
        fields = ["id", "event_type", "name", "channels", "recipients", "throttle_minutes", "is_active"]
        read_only_fields = ["id", "is_active"]


class RuleUpdateSerializer(RuleSerializer):
    class Meta(RuleSerializer.Meta):
        read_only_fields = ["id", "is_active", "event_type"]


class TemplateSerializer(serializers.ModelSerializer[NotificationTemplate]):
    channel = serializers.ChoiceField(choices=Channel.choices)
    language = serializers.ChoiceField(choices=Language.choices)
    body = serializers.CharField(max_length=10000, trim_whitespace=False)

    class Meta:
        model = NotificationTemplate
        fields = ["id", "event_type", "channel", "language", "subject", "body"]
        read_only_fields = ["id"]
        validators: list = []  # uniqueness per organization is the service's job (409, or reviving a removed row)


class TemplateUpdateSerializer(TemplateSerializer):
    class Meta(TemplateSerializer.Meta):
        read_only_fields = ["id", "event_type", "channel", "language"]


class TemplatePreviewSerializer(serializers.Serializer[Any]):
    event_type = serializers.CharField(max_length=120)
    subject = serializers.CharField(max_length=300)
    body = serializers.CharField(max_length=10000, trim_whitespace=False)


class RenderedTemplateSerializer(serializers.Serializer[Any]):
    subject = serializers.CharField()
    body = serializers.CharField()


class DeliverySerializer(serializers.ModelSerializer[NotificationDelivery]):
    class Meta:
        model = NotificationDelivery
        fields = [
            "id", "event_type", "channel", "recipient", "subject", "status", "attempts", "error", "sent_at",
            "created_at",
        ]  # fmt: skip
        read_only_fields = fields


class EmailConfigSerializer(serializers.Serializer[Any]):
    """Response: the password is never part of it."""

    configured = serializers.BooleanField()
    has_password = serializers.BooleanField()
    host = serializers.CharField(required=False)
    port = serializers.IntegerField(required=False)
    security = serializers.ChoiceField(choices=Security.choices, required=False)
    username = serializers.CharField(required=False)
    from_email = serializers.CharField(required=False)
    from_name = serializers.CharField(required=False)
    reply_to = serializers.CharField(required=False)
    admin_bcc = serializers.CharField(required=False)
    timeout = serializers.IntegerField(required=False)
    is_active = serializers.BooleanField(required=False)
    last_test_at = serializers.DateTimeField(required=False, allow_null=True)
    last_test_status = serializers.CharField(required=False)


class EmailConfigWriteSerializer(serializers.Serializer[Any]):
    host = serializers.RegexField(r"^[A-Za-z0-9.:_-]+$", max_length=253)
    port = serializers.IntegerField(min_value=1, max_value=65535)
    security = serializers.ChoiceField(choices=Security.choices)
    username = serializers.CharField(max_length=254, allow_blank=True, required=False)
    password = serializers.CharField(
        max_length=500, allow_blank=True, required=False, write_only=True, trim_whitespace=False
    )
    from_email = serializers.EmailField()
    from_name = serializers.RegexField(r"^[^\r\n]*$", max_length=200, allow_blank=True, required=False)
    reply_to = serializers.EmailField(allow_blank=True, required=False)
    admin_bcc = serializers.EmailField(allow_blank=True, required=False)
    timeout = serializers.IntegerField(min_value=1, max_value=60, required=False)
    is_active = serializers.BooleanField(required=False)


class TestEmailSerializer(serializers.Serializer[Any]):
    to = serializers.EmailField(required=False, allow_blank=True)


class TestEmailResultSerializer(serializers.Serializer[Any]):
    sent = serializers.BooleanField()
    error = serializers.CharField(allow_blank=True)
