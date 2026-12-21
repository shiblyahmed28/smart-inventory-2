"""The active organization of a request (docs/API.md §1 and §3, step 2).

`X-Organization-Id` must name an organization the caller is an active member of (a super admin may name any active
one). Without the header the caller's default membership is used. No membership at all: 403.
"""

from __future__ import annotations

import uuid
from typing import Any, cast

from rest_framework.request import Request

from core.accounts.models import User
from core.common.exceptions import ApiError, PermissionDeniedError, ValidationFailed

from . import selectors
from .models import Organization, OrganizationMembership

HEADER = "X-Organization-Id"


def _forbidden(en: str, bn: str) -> PermissionDeniedError:
    return PermissionDeniedError(en, message_bn=bn, code="organization_forbidden")


def resolve_organization(user: User, header: str | None) -> tuple[Organization, OrganizationMembership | None]:
    if header:
        try:
            organization_id = uuid.UUID(header.strip())
        except ValueError:
            raise ValidationFailed(
                f"{HEADER} must be a UUID.",
                message_bn=f"{HEADER} অবশ্যই একটি UUID হতে হবে।",
                details=[{"field": HEADER, "code": "invalid", "message": "A UUID is required."}],
            ) from None
        membership = selectors.active_membership(user, organization_id)
        if membership is not None:
            return membership.organization, membership
        if user.is_super_admin:  # bypasses membership, not the organization's own active state
            organization = selectors.active_organization(organization_id)
            if organization is not None:
                return organization, None
        raise _forbidden("You are not a member of this organization.", "আপনি এই প্রতিষ্ঠানের সদস্য নন।")
    membership = selectors.default_membership(user)
    if membership is None:
        raise _forbidden(
            "No organization selected and you have no default organization.",
            "কোনো প্রতিষ্ঠান নির্বাচিত নয় এবং আপনার ডিফল্ট প্রতিষ্ঠান নেই।",
        )
    return membership.organization, membership


def attach_organization(request: Request) -> Organization:
    """Resolve once per request and expose `request.organization` / `request.membership`."""
    existing = getattr(request, "organization", None)
    if existing is not None:
        return existing
    organization, membership = resolve_organization(cast(User, request.user), request.headers.get(HEADER))
    request.organization = organization  # type: ignore[attr-defined]
    request.membership = membership  # type: ignore[attr-defined]
    return organization


def current_organization(request: Any) -> Organization:
    """The organization the permission class resolved. Views call this, never the header."""
    return request.organization


def try_resolve_organization(request: Request) -> Organization | None:
    """The organization the request names (header, else the default), or None when there is none to use. For
    endpoints that must work without an organization context (`/me/`)."""
    try:
        return attach_organization(request)
    except ApiError:
        return None
