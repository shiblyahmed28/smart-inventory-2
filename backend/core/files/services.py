"""Writes for attachments: upload, and issuing / redeeming short-lived signed download links."""

from __future__ import annotations

import hashlib
import unicodedata
import uuid
from pathlib import PurePosixPath
from typing import Any

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError, PermissionDeniedError, ValidationFailed
from core.organizations import services as organization_services
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors
from core.settings_registry import selectors as settings_registry

from . import selectors, sniff
from .models import Attachment

SALT = "core.files.download"


def _invalid(code: str, en: str, bn: str) -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": "file", "code": code, "message": en}])


def _clean_name(name: str) -> str:
    name = PurePosixPath(name.replace("\\", "/")).name
    name = "".join(ch for ch in unicodedata.normalize("NFC", name) if unicodedata.category(ch) not in ("Cc", "Cf"))
    return name.strip()[-255:] or "file"


def upload(
    actor: User, organization: Organization, owner_type: str, owner_id: uuid.UUID, upload_file: Any
) -> Attachment:
    """Store `upload_file` (a Django `UploadedFile`) on the owner record, after checking scope, size and content."""
    owner = selectors.owner_record(actor, organization, owner_type, owner_id)
    selectors.owner_record(actor, organization, owner_type, owner_id, selectors.UPLOAD)

    megabytes = settings_registry.get("files.max_upload_mb", org=organization)
    limit = megabytes * 1024 * 1024
    data: bytes = upload_file.read(limit + 1)
    if len(data) > limit:
        raise _invalid(
            "too_large", f"The file is larger than {megabytes} MB.", f"ফাইলটি {megabytes} মেগাবাইটের চেয়ে বড়।"
        )
    if not data:
        raise _invalid("empty", "The file is empty.", "ফাইলটি খালি।")
    name = _clean_name(str(upload_file.name or ""))
    content_type = sniff.content_type_of(data, name)
    if content_type is None or content_type not in settings_registry.get("files.allowed_types", org=organization):
        raise _invalid("type_not_allowed", "This type of file is not allowed.", "এই ধরনের ফাইল অনুমোদিত নয়।")

    # FUTURE(14.2): virus scan here, before anything is stored.
    key = f"{organization.pk}/{timezone.now():%Y/%m}/{uuid.uuid4().hex}"
    storage = selectors.storage()
    storage.save(key, data)
    try:
        with transaction.atomic():
            attachment = Attachment.objects.create(
                organization=organization,
                owner_type=owner_type,
                owner_id=owner_id,
                file=key,
                original_name=name,
                content_type=content_type,
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                uploaded_by=actor,
                created_by=actor,
                updated_by=actor,
            )
            fields = ("owner_type", "owner_id", "original_name", "content_type", "size", "sha256")
            changes = audit.diff({}, audit.snapshot(attachment, fields))
            audit.record(actor, "files.attachment.uploaded", attachment, changes, org_unit_id=owner.org_unit_id)
    except BaseException:
        storage.delete(key)  # no row points at it
        raise
    return attachment


@transaction.atomic
def set_organization_logo(actor: User, organization: Organization, attachment_id: uuid.UUID | None) -> None:
    """Show an image already attached to the organization as its logo, or (with `None`) show no logo."""
    scope = rbac_selectors.effective_scope(actor, organization, "orgs.organization.manage")
    if not scope.includes_unit(None):
        raise PermissionDeniedError()
    path = ""
    if attachment_id is not None:
        attachment = (
            Attachment.objects.for_org(organization)
            .filter(pk=attachment_id, owner_type=selectors.LOGO_OWNER, owner_id=organization.pk, is_active=True)
            .first()
        )
        if attachment is None:
            raise NotFoundError()
        if attachment.content_type not in selectors.LOGO_TYPES:
            raise _invalid(
                "not_an_image",
                "A logo must be a PNG, JPEG or WebP image.",
                "লোগো অবশ্যই PNG, JPEG বা WebP ছবি হতে হবে।",
            )
        path = str(attachment.pk)
    organization_services.update_organization(actor, organization, {"logo_path": path})


def issue_download_url(actor: User, organization: Organization, attachment: Attachment) -> str:
    """A path that serves the file for `ATTACHMENT_URL_SECONDS`, to whoever holds it, as long as `actor` may still
    see the attachment when it is used."""
    owner = selectors.owner_record(actor, organization, attachment.owner_type, attachment.owner_id)
    audit.record(actor, "files.attachment.download_link_issued", attachment, org_unit_id=owner.org_unit_id)
    token = signing.dumps({"a": str(attachment.pk), "u": str(actor.pk)}, salt=SALT)
    return reverse("attachment-download", kwargs={"token": token})


def redeem(token: str) -> Attachment:
    """The attachment a download link points at. A bad, expired or no longer authorized link is a plain 404."""
    try:
        payload = signing.loads(token, salt=SALT, max_age=settings.ATTACHMENT_URL_SECONDS)
        attachment_id, user_id = uuid.UUID(payload["a"]), uuid.UUID(payload["u"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise NotFoundError() from None
    user = User.objects.filter(pk=user_id, is_active=True).first()
    attachment = (
        Attachment.objects.select_related("organization")
        .filter(pk=attachment_id, is_active=True, organization__is_active=True)
        .first()
    )
    if user is None or attachment is None:
        raise NotFoundError()
    return selectors.get_attachment(user, attachment.organization, attachment.pk)
