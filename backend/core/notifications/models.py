"""Notification rules, wording overrides, in-app notifications, the e-mail delivery log and SMTP settings."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.common.crypto import EncryptedTextField
from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class Channel(models.TextChoices):
    IN_APP = "IN_APP"
    EMAIL = "EMAIL"
    # FUTURE(13.5): SMS


class Language(models.TextChoices):
    EN = "en"
    BN = "bn"


class NotificationRule(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """Who hears about one kind of event, and how."""

    event_type = models.CharField(max_length=120)
    name = models.CharField(max_length=200)
    channels = models.JSONField(default=list)  # Channel values
    recipients = models.JSONField(default=dict)  # roles, warehouse_roles, users, emails, event_user
    throttle_minutes = models.PositiveIntegerField(default=0)  # per recipient and channel; 0 = no throttle

    class Meta:
        ordering = ["event_type", "name"]
        indexes = [models.Index(fields=["organization", "event_type"], name="notif_rule_org_event")]

    def __str__(self) -> str:
        return f"{self.event_type}: {self.name}"


class NotificationTemplate(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """An organization's own wording of one event, channel and language."""

    event_type = models.CharField(max_length=120)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    language = models.CharField(max_length=2, choices=Language.choices)
    subject = models.CharField(max_length=300)
    body = models.TextField()

    class Meta:
        ordering = ["event_type", "channel", "language"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "event_type", "channel", "language"], name="uniq_notification_template"
            )
        ]

    def __str__(self) -> str:
        return f"{self.event_type} {self.channel} {self.language}"


class Notification(BaseModel, OrgOwnedModel):
    """One in-app notification of one person."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    rule = models.ForeignKey(NotificationRule, null=True, on_delete=models.PROTECT, related_name="+")
    event_type = models.CharField(max_length=120)
    event_id = models.UUIDField()
    title = models.CharField(max_length=300)
    body = models.TextField()
    link = models.CharField(max_length=300, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["event_id", "user"], name="uniq_notification_per_event_user")]
        indexes = [
            models.Index(fields=["organization", "user", "created_at"], name="notif_org_user_created"),
            models.Index(fields=["organization", "user"], condition=Q(read_at__isnull=True), name="notif_unread"),
        ]

    def __str__(self) -> str:
        return self.title


class DeliveryStatus(models.TextChoices):
    QUEUED = "QUEUED"
    SENT = "SENT"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class NotificationDelivery(BaseModel, OrgOwnedModel):
    """One message to one address outside the app: what was to be sent and what happened to it."""

    rule = models.ForeignKey(NotificationRule, null=True, on_delete=models.PROTECT, related_name="+")
    event_type = models.CharField(max_length=120)
    event_id = models.UUIDField()
    channel = models.CharField(max_length=10, choices=Channel.choices)
    recipient = models.CharField(max_length=254)
    subject = models.CharField(max_length=300)
    body_text = models.TextField()
    body_html = models.TextField()
    attachments = models.JSONField(default=list, blank=True)  # [{name, content_type, key}] in the file storage
    status = models.CharField(max_length=10, choices=DeliveryStatus.choices, default=DeliveryStatus.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    provider_message_id = models.CharField(max_length=300, blank=True, default="")
    error = models.CharField(max_length=500, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["event_id", "channel", "recipient"], name="uniq_delivery_per_event")
        ]
        indexes = [models.Index(fields=["organization", "created_at"], name="notif_delivery_org_created")]

    def __str__(self) -> str:
        return f"{self.event_type} -> {self.channel} ({self.status})"


class Security(models.TextChoices):
    NONE = "NONE"
    TLS = "TLS"  # STARTTLS
    SSL = "SSL"


class EmailConfiguration(BaseModel, OrgOwnedModel):
    """An organization's own SMTP server. Without an active row the environment's settings are used."""

    host = models.CharField(max_length=253)
    port = models.PositiveIntegerField(default=587)
    security = models.CharField(max_length=4, choices=Security.choices, default=Security.TLS)
    username = models.CharField(max_length=254, blank=True, default="")
    password = EncryptedTextField(null=True, blank=True)
    from_email = models.EmailField()
    from_name = models.CharField(max_length=200, blank=True, default="")
    reply_to = models.EmailField(blank=True, default="")
    admin_bcc = models.EmailField(blank=True, default="")  # empty: ADMIN_NOTIFICATION_EMAIL
    timeout = models.PositiveSmallIntegerField(default=10)
    is_active = models.BooleanField(default=True)
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_status = models.CharField(max_length=10, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization"], name="uniq_email_configuration_per_org")]

    def __str__(self) -> str:
        return f"{self.host}:{self.port}"
