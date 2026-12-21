"""Saving how a dashboard is arranged: one's own, or the default of a role (8.1)."""

from __future__ import annotations

import uuid
from typing import Any

from django.db import transaction

from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError, ValidationFailed
from core.organizations.models import Organization
from core.rbac import selectors as rbac

from ..models import SavedDashboardLayout
from ..widgets import Dashboard


def _invalid(message: str, message_bn: str) -> ValidationFailed:
    return ValidationFailed(
        message, message_bn=message_bn, details=[{"field": "layout", "code": "invalid", "message": message}]
    )


def check(dashboard: Dashboard, layout: list[dict[str, Any]]) -> None:
    codes = [x["code"] for x in layout]
    if len(codes) != len(set(codes)) or set(codes) - set(dashboard.widgets):
        raise _invalid(
            "Each widget of this dashboard appears once at most.",
            "এই ড্যাশবোর্ডের প্রতিটি উইজেট একবারের বেশি থাকবে না।",
        )
    if any(x["x"] + x["w"] > 12 for x in layout):
        raise _invalid("A widget does not fit in 12 columns.", "একটি উইজেট ১২ কলামে আঁটে না।")


def _write(
    actor: User, organization: Organization, dashboard: Dashboard, data: dict[str, Any], **owner: Any
) -> SavedDashboardLayout:
    check(dashboard, data["layout"])
    row, _ = SavedDashboardLayout.objects.select_for_update().get_or_create(
        organization=organization, dashboard=dashboard.code, defaults={"created_by": actor}, **owner
    )
    row.layout, row.updated_by = data["layout"], actor
    if "filters" in data:
        row.filters = data["filters"]
    row.save()
    return row


@transaction.atomic
def save_own(actor: User, organization: Organization, dashboard: Dashboard, data: dict[str, Any]) -> None:
    _write(actor, organization, dashboard, data, user=actor)


@transaction.atomic
def reset_own(actor: User, organization: Organization, dashboard: Dashboard) -> None:
    SavedDashboardLayout.objects.for_org(organization).filter(dashboard=dashboard.code, user=actor).delete()


@transaction.atomic
def save_for_role(
    actor: User, organization: Organization, dashboard: Dashboard, role_id: uuid.UUID, data: dict[str, Any]
) -> None:
    role = rbac.roles(organization).filter(pk=role_id).first()
    if role is None:
        raise NotFoundError()
    row = _write(actor, organization, dashboard, data, role=role)
    audit.record(actor, "analytics.role_layout.saved", row, {"after": {"role": role.code, "dashboard": dashboard.code}})
