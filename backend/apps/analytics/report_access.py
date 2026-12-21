"""Who may do what with which report, and over which warehouses (8.3, invariant 12).

A role grants actions on a report; an action reaches the warehouses of the assignments whose role grants it, never more
than the person's sight of the report's data and of reports at all. So a role that may only look at one warehouse does
not lend its reach to another role that may export."""

from __future__ import annotations

import uuid
from typing import Any

from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.organizations.models import Organization
from core.rbac.models import Role
from core.rbac.scope import Scope
from core.rbac.selectors import effective_scope, role_scopes

from .models import ReportAction, ReportRoleAccess
from .reports import ReportDefinition

USE, EXPORT = "analytics.report.view", "analytics.report.export"


def actions_of(definition: ReportDefinition, role: Role, rows: dict[Any, ReportRoleAccess]) -> set[str]:
    """The organization's own row for the role wins; without one, the report's default for the role code."""
    row = rows.get((role.pk, definition.code))
    if row is None:
        return set(definition.default_access.get(role.code, ()))
    return {action for action in ReportAction.values if getattr(row, f"can_{action}")}


def access_rows(organization: Organization) -> dict[Any, ReportRoleAccess]:
    return {(row.role_id, row.report_code): row for row in ReportRoleAccess.objects.for_org(organization)}


def _reached(scope: Scope, everywhere: set[uuid.UUID]) -> set[uuid.UUID]:
    if not scope.granted:
        return set()
    return set(everywhere) if scope.everything else everywhere & scope.warehouse_ids


class Access:
    """One person's standing in one organization; build it once per request or job."""

    def __init__(self, actor: User, organization: Organization) -> None:
        self.actor, self.organization = actor, organization
        self.everywhere = set(warehouses.warehouses(organization).values_list("pk", flat=True))
        self.super_admin = actor.is_active and actor.is_super_admin
        self.roles = [] if self.super_admin else role_scopes(actor, organization)
        self.rows = {} if self.super_admin else access_rows(organization)

    def may(self, definition: ReportDefinition, action: str) -> bool:
        if self.super_admin:
            return True
        if not effective_scope(self.actor, self.organization, definition.data_permission).granted:
            return False  # nothing of this report could ever be shown to them
        audit_only = not definition.warehouse_based
        if audit_only and not effective_scope(self.actor, self.organization, definition.data_permission).everything:
            return False
        if action != ReportAction.VIEW and not effective_scope(self.actor, self.organization, EXPORT).granted:
            return False
        return any(
            action in actions and ReportAction.VIEW in actions
            for actions in (actions_of(definition, role, self.rows) for role, _ in self.roles)
        )

    def permitted(self, permission: str, among: set[uuid.UUID]) -> set[uuid.UUID]:
        return _reached(effective_scope(self.actor, self.organization, permission), among)

    def warehouses_for(self, definition: ReportDefinition, action: str) -> set[uuid.UUID]:
        if not definition.warehouse_based:
            return set()
        base = self.permitted(definition.data_permission, self.permitted(USE, self.everywhere))
        if self.super_admin:
            return base
        if action != ReportAction.VIEW:
            base = self.permitted(EXPORT, base)
        granted: set[uuid.UUID] = set()
        for role, scope in self.roles:
            actions = actions_of(definition, role, self.rows)
            if action in actions and ReportAction.VIEW in actions:
                granted |= _reached(scope, self.everywhere)
        return base & granted
