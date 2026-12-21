"""Audit log, login history and API sessions (docs/modules/audit.md).

`AuditLog` is append-only twice over: the Python guards below, and the `prevent_mutation()` trigger of migration 0002.
`LoginEvent` and `ApiSession` belong to a person, not to an organization (users are global), so they carry no
`organization_id`; reads reach them through the members of the active organization (selectors.py).
"""

from __future__ import annotations

from typing import Any, NoReturn, Self

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models.functions import Now

from core.common.models import UUIDv7


class AppendOnlyError(RuntimeError):
    """An audit row was about to be changed or removed."""


def _refuse() -> NoReturn:
    raise AppendOnlyError("Audit log rows are append-only: they are never updated or deleted.")


class AuditLogQuerySet(models.QuerySet["AuditLog"]):
    def update(self, **kwargs: Any) -> NoReturn:
        _refuse()

    def delete(self) -> NoReturn:
        _refuse()

    def bulk_update(self, *args: Any, **kwargs: Any) -> NoReturn:
        _refuse()

    def for_org(self, organization: Any) -> Self:
        return self.filter(organization_id=getattr(organization, "pk", organization))


class ActorType(models.TextChoices):
    USER = "USER", "User"
    SYSTEM = "SYSTEM", "System"
    API_CLIENT = "API_CLIENT", "API client"  # FUTURE(13.1): the external REST API


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, db_default=UUIDv7(), editable=False)
    # No DB constraints on the references: a row can never be updated, so it must not need to follow (or block) what
    # happens to the rows it names. NULL organization: an action on a global record (a person's own preferences).
    organization = models.ForeignKey(
        "organizations.Organization",
        null=True,
        blank=True,
        db_constraint=False,
        db_index=False,
        on_delete=models.DO_NOTHING,
        related_name="+",
    )
    # The organization unit the object belonged to when the entry was written; unit-scoped readers filter on it.
    org_unit_id = models.UUIDField(null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        db_constraint=False,
        db_index=False,
        on_delete=models.DO_NOTHING,
        related_name="+",
    )
    actor_type = models.CharField(max_length=20, choices=ActorType.choices)
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.UUIDField()
    object_repr = models.CharField(max_length=300, blank=True, default="")
    changes = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True, default="")
    request_id = models.CharField(max_length=64, blank=True, default="")
    at = models.DateTimeField(db_default=Now(), editable=False)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]  # UUIDv7: newest first
        indexes = [
            models.Index(fields=["organization", "object_type", "object_id", "at"], name="audit_org_object_idx"),
            models.Index(fields=["organization", "id"], name="audit_org_id_idx"),
            models.Index(fields=["organization", "at"], name="audit_org_at_idx"),
            models.Index(fields=["actor", "at"], name="audit_actor_at_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.action} {self.object_type}:{self.object_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            _refuse()
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> NoReturn:
        _refuse()


class LoginEvent(models.Model):
    """One Keycloak user event, copied by `audit.sync_login_events`. `keycloak_event_id` makes the copy idempotent."""

    id = models.UUIDField(primary_key=True, db_default=UUIDv7(), editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    username_attempted = models.CharField(max_length=255, blank=True, default="")
    event_type = models.CharField(max_length=64)
    keycloak_event_id = models.CharField(max_length=128, unique=True)
    keycloak_session_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True, default="")
    browser = models.CharField(max_length=60, blank=True, default="")
    os = models.CharField(max_length=60, blank=True, default="")
    device = models.CharField(max_length=20, blank=True, default="")
    geo_country = models.CharField(max_length=100, null=True, blank=True)
    geo_city = models.CharField(max_length=100, null=True, blank=True)
    at = models.DateTimeField()

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["user", "at"], name="login_event_user_at_idx")]

    def __str__(self) -> str:
        return f"{self.event_type} {self.username_attempted} {self.at}"


class EndReason(models.TextChoices):
    LOGOUT = "LOGOUT", "Signed out"
    FORCED = "FORCED", "Ended by force logout"
    EXPIRED = "EXPIRED", "Expired"


class ApiSession(models.Model):
    """A Keycloak session (`sid` claim) that has called this API."""

    id = models.UUIDField(primary_key=True, db_default=UUIDv7(), editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    keycloak_session_id = models.CharField(max_length=128, unique=True)
    started_at = models.DateTimeField()
    last_seen_at = models.DateTimeField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True, default="")
    ended_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=10, choices=EndReason.choices, blank=True, default="")

    class Meta:
        ordering = ["-last_seen_at"]
        indexes = [models.Index(fields=["user", "last_seen_at"], name="api_session_user_seen_idx")]

    def __str__(self) -> str:
        return f"session {self.keycloak_session_id} of {self.user_id}"
