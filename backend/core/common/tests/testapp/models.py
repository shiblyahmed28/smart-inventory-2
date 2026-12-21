"""Throwaway models used only by the core.common tests (installed by config.settings.test only)."""

from django.db import models

from core.common.crypto import EncryptedTextField
from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel, VersionedModel


class Widget(BaseModel, OrgOwnedModel, SoftDeleteModel, VersionedModel):
    name = models.CharField(max_length=50)
    qty = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    secret = EncryptedTextField(null=True, blank=True)
