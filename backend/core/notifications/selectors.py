"""Reads of the notifications app, including who receives an event."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import QuerySet

from core.accounts import selectors as account_selectors
from core.accounts.models import User
from core.organizations import selectors as organization_selectors
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors

from .models import Notification, NotificationDelivery, NotificationRule, NotificationTemplate
from .registry import EventContext, EventTypeDef


def rules(organization: Organization) -> QuerySet[NotificationRule]:
    return NotificationRule.objects.for_org(organization)


def templates(organization: Organization) -> QuerySet[NotificationTemplate]:
    return NotificationTemplate.objects.for_org(organization).filter(is_active=True)


def deliveries(organization: Organization) -> QuerySet[NotificationDelivery]:
    return NotificationDelivery.objects.for_org(organization)


def of_user(organization: Organization, user: User) -> QuerySet[Notification]:
    return Notification.objects.for_org(organization).filter(user=user)


def unread_count(organization: Organization, user: User) -> int:
    return of_user(organization, user).filter(read_at__isnull=True).count()


def _covers(user: User, organization_id: uuid.UUID, permission: str | None, context: EventContext) -> bool:
    """May a user who is named in a rule see this event? Only asked when the event belongs to a unit or a warehouse."""
    if context.warehouse_id is None and context.org_unit_id is None:
        return True
    if permission is None:
        return context.warehouse_id is None
    scope = rbac_selectors.effective_scope(user, organization_id, permission)
    if context.warehouse_id is not None:
        return scope.granted and (scope.everything or context.warehouse_id in scope.warehouse_ids)
    return scope.includes_unit(context.org_unit_id)


def recipients(rule: NotificationRule, definition: EventTypeDef, context: EventContext) -> tuple[list[User], list[str]]:
    """(people in the organization, outside e-mail addresses) that `rule` sends this event to.

    Roles reach only holders whose assignment covers the event's warehouse or unit (AGENTS.md invariant 12). Named users
    must hold the event type's permission there. Everybody must be an active member of the organization.
    """
    organization_id = rule.organization_id
    spec: dict[str, Any] = rule.recipients
    ids: set[uuid.UUID] = set()
    if spec.get("event_user") and context.subject_user_id is not None:
        ids.add(context.subject_user_id)
    if definition.subject_only:
        members = organization_selectors.active_member_ids(organization_id, ids)
        return list(account_selectors.active_users(members)), []

    if spec.get("roles"):
        ids |= rbac_selectors.user_ids_with_role_in_scope(
            organization_id, spec["roles"], org_unit_id=context.org_unit_id, warehouse_id=context.warehouse_id
        )
    if spec.get("warehouse_roles") and context.warehouse_id is not None:
        ids |= rbac_selectors.user_ids_with_role_in_scope(
            organization_id, spec["warehouse_roles"], warehouse_id=context.warehouse_id, warehouse_assignments_only=True
        )
    named = {uuid.UUID(str(value)) for value in spec.get("users", [])}
    members = organization_selectors.active_member_ids(organization_id, ids | named)
    people = [
        user
        for user in account_selectors.active_users(members)
        if user.pk in ids or _covers(user, organization_id, definition.permission, context)
    ]
    return people, list(spec.get("emails", []))
