"""Reads of the audit app.

Audit entries belong to an organization and carry the unit of their object. Login events and sessions belong to a
person: an administrator reaches them through the members of the active organization that their scope reaches, minus
super admins and minus people who also belong to another organization (their sign-ins are not this organization's
business; only a super admin sees them).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from django.conf import settings
from django.db.models import Q, QuerySet
from django.utils import timezone

from core.accounts import selectors as account_selectors
from core.accounts.models import User
from core.organizations import selectors as org_selectors
from core.organizations.models import Organization
from core.rbac.scope import Scope

from .models import ApiSession, AuditLog, LoginEvent


def audit_logs(organization: Organization) -> QuerySet[AuditLog]:
    """Entries of one organization. The view narrows them to the caller's units (`scope_field = "org_unit_id"`)."""
    return AuditLog.objects.for_org(organization)


def system_audit_logs() -> QuerySet[AuditLog]:
    """Entries that belong to no organization: system-level settings and module flags, the person-level session end,
    account provisioning. Only a super admin may read them (the view checks)."""
    return AuditLog.objects.filter(organization__isnull=True)


def visible_person_ids(actor: User, organization: Organization, scope: Scope) -> QuerySet[User, uuid.UUID]:
    people: QuerySet[Any] = account_selectors.users_of(organization)
    if not scope.everything:
        people = people.filter(profile__org_unit_id__in=scope.org_unit_ids)
    if not actor.is_super_admin:
        people = people.filter(is_super_admin=False).exclude(
            pk__in=org_selectors.user_ids_with_membership_elsewhere(organization)
        )
    return people.values_list("id", flat=True)


def login_events(actor: User, organization: Organization, scope: Scope) -> QuerySet[LoginEvent]:
    return LoginEvent.objects.filter(user_id__in=visible_person_ids(actor, organization, scope))


def sessions(actor: User, organization: Organization, scope: Scope) -> QuerySet[ApiSession]:
    return ApiSession.objects.filter(user_id__in=visible_person_ids(actor, organization, scope)).select_related("user")


def open_only(queryset: QuerySet[ApiSession]) -> QuerySet[ApiSession]:
    """Sessions not ended and seen within the realm's idle timeout. A session that Keycloak let time out never calls
    us again, so nothing ends its row; it is hidden here instead. The row is left alone on purpose: `admit()` refuses
    any token whose row has `ended_at`, so ending it by a guess would sign a live person out. A later request of the
    same session updates `last_seen_at` and it is listed again."""
    cutoff = timezone.now() - timedelta(seconds=settings.SESSION_IDLE_SECONDS)
    return queryset.filter(ended_at__isnull=True, last_seen_at__gte=cutoff)


def own_sessions(user: User) -> QuerySet[ApiSession]:
    return ApiSession.objects.filter(user=user).select_related("user")


def own_login_events(user: User) -> QuerySet[LoginEvent]:
    return LoginEvent.objects.filter(user=user)


def audit_between(
    organization: Organization, date_from: date | None, date_to: date | None, search: str = ""
) -> QuerySet[AuditLog]:
    """The entries of the days given (inclusive, server time zone), oldest first; `search` over who, what and which."""
    rows = audit_logs(organization)
    zone = timezone.get_current_timezone()
    if date_from is not None:
        rows = rows.filter(at__gte=datetime.combine(date_from, time.min, tzinfo=zone))
    if date_to is not None:
        rows = rows.filter(at__lt=datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=zone))
    if term := search.strip():
        rows = rows.filter(
            Q(action__icontains=term)
            | Q(object_repr__icontains=term)
            | Q(actor__username__icontains=term)
            | Q(actor__display_name__icontains=term)
        )
    return rows.order_by("at", "id")
