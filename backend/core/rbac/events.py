"""Events of the rbac app that can notify somebody (see core/notifications/registry.py)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from core.accounts import selectors as account_selectors
from core.notifications.registry import DefaultRule, EventContext, EventTypeDef, Text, register

from .models import RoleAssignment


def _assignment_context(payload: Mapping[str, Any]) -> EventContext | None:
    assignment = (
        RoleAssignment.objects.filter(
            pk=uuid.UUID(str(payload["assignment_id"])),
            organization_id=uuid.UUID(str(payload["organization_id"])),
            is_active=True,
        )
        .select_related("user", "role")
        .first()
    )
    if assignment is None:
        return None
    user, role = assignment.user, assignment.role
    return EventContext(
        data={
            "user_name": user.display_name or user.username,
            "role_name_en": role.name_en,
            "role_name_bn": role.name_bn or role.name_en,
        },
        subject_user_id=user.pk,
        org_unit_id=account_selectors.unit_id_of(user),
        link=f"/admin/users/{user.pk}",
    )


register(
    EventTypeDef(
        code="rbac.assignment.created",
        name_en="Role granted",
        name_bn="ভূমিকা প্রদান",
        build=_assignment_context,
        permission="rbac.role.view",
        admin_bcc=True,
        variables=("user_name", "role_name_en", "role_name_bn", "organization_name", "recipient_name"),
        default_rule=DefaultRule(("EMAIL", "IN_APP"), {"event_user": True}),
        templates={
            "en": Text(
                "Role granted: {{ role_name_en }}",
                "{{ user_name }} was given the role {{ role_name_en }} in {{ organization_name }}.",
            ),
            "bn": Text(
                "ভূমিকা প্রদান: {{ role_name_bn }}",
                "{{ organization_name }} প্রতিষ্ঠানে {{ user_name }} কে {{ role_name_bn }} ভূমিকা দেওয়া হয়েছে।",
            ),
        },
    )
)
