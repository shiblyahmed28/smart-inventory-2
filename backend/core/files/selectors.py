"""Reads for attachments. An attachment is reachable only through its owner record: the caller needs the files
permission AND the owner's own view permission, both in a scope that reaches the owner. Anything else is a 404."""

from __future__ import annotations

import uuid
from typing import BinaryIO, cast

from core.accounts.models import User
from core.common.adapters import registry
from core.common.exceptions import NotFoundError
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors
from core.rbac.scope import Scope

from . import owners
from .adapters.storage import FileStorage
from .models import Attachment

VIEW = "files.attachment.view"
UPLOAD = "files.attachment.upload"


def storage() -> FileStorage:
    return cast(FileStorage, registry.get("file_storage"))


def owner_record(
    user: User, organization: Organization, owner_type: str, owner_id: uuid.UUID, permission: str = VIEW
) -> owners.OwnerRecord:
    """The owner record, if `user` may use `permission` on it. Raises `NotFoundError` otherwise."""
    kind = owners.get(owner_type)
    record = kind.resolve(organization, owner_id) if kind else None
    if kind is None or record is None:
        raise NotFoundError()
    wanted = [permission] if kind.view_permission is None else [permission, kind.view_permission]
    for code in wanted:
        scope = rbac_selectors.effective_scope(user, organization, code)
        if not (_reaches(scope, record) or (scope.granted and user.pk in record.own_user_ids)):
            raise NotFoundError()
    return record


def _reaches(scope: Scope, record: owners.OwnerRecord) -> bool:
    if record.warehouse_id is None:
        return scope.includes_unit(record.org_unit_id)
    return scope.granted and (scope.everything or record.warehouse_id in scope.warehouse_ids)


def attachments_of(user: User, organization: Organization, owner_type: str, owner_id: uuid.UUID) -> list[Attachment]:
    owner_record(user, organization, owner_type, owner_id)
    return list(
        Attachment.objects.for_org(organization)
        .filter(owner_type=owner_type, owner_id=owner_id, is_active=True)
        .order_by("-id")
    )


def get_attachment(user: User, organization: Organization, pk: uuid.UUID) -> Attachment:
    attachment = Attachment.objects.for_org(organization).filter(pk=pk, is_active=True).first()
    if attachment is None:
        raise NotFoundError()
    owner_record(user, organization, attachment.owner_type, attachment.owner_id)
    return attachment


LOGO_OWNER = "organizations.organization"
LOGO_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})  # no SVG: it can carry script


def organization_logo(organization: Organization) -> Attachment | None:
    """The image `logo_path` points at, if it is still a usable image attached to this organization."""
    try:
        pk = uuid.UUID(organization.logo_path)
    except ValueError:
        return None
    return (
        Attachment.objects.for_org(organization)
        .filter(pk=pk, owner_type=LOGO_OWNER, owner_id=organization.pk, is_active=True, content_type__in=LOGO_TYPES)
        .first()
    )


def open_file(attachment: Attachment) -> BinaryIO:
    try:
        return storage().open(attachment.file)
    except FileNotFoundError:
        raise NotFoundError() from None
