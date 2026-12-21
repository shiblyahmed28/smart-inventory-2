"""Attachments on any record (docs/modules/audit.md). The bytes live in the `file_storage` adapter."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class Attachment(BaseModel, OrgOwnedModel, SoftDeleteModel):
    owner_type = models.CharField(max_length=100)  # a type registered in owners.py, e.g. "accounts.employee"
    owner_id = models.UUIDField()
    file = models.CharField(max_length=300, unique=True)  # key in the storage adapter; never shown to clients
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=150)  # sniffed from the bytes, not taken from the client
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "owner_type", "owner_id"], name="attachment_owner_idx")]

    def __str__(self) -> str:
        return self.original_name
