"""Saved reports of a person, and which roles may run and export which report."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping
from typing import Any

from django.db import IntegrityError, transaction

from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError, PermissionDeniedError
from core.organizations.models import Organization
from core.rbac import selectors as rbac

from ..models import ReportAction, ReportRoleAccess, SavedReport
from ..report_access import Access, access_rows, actions_of
from .reports import definition_of, invalid, plain_filters, prepare

MANAGE = "analytics.report.manage"
MAX_SAVED = 50


def _taken() -> Exception:
    return invalid(
        "name", "You already have a saved report with this name.", "এই নামে একটি সংরক্ষিত প্রতিবেদন আছে।", "unique"
    )


def _checked(actor: User, organization: Organization, code: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """A choice is saved only if it could be run now. What is kept is what was chosen, not the defaults of today, so
    a report of "the last 30 days" stays one."""
    prepared = prepare(Access(actor, organization), code, params)
    given = dict(params.get("filters") or {})
    given.pop("warehouses", None)
    filters = plain_filters(given)
    if prepared.chosen:
        filters["warehouses"] = [str(x) for x in prepared.chosen]
    return {
        "columns": [c.key for c in prepared.columns],
        "mode": "combined" if prepared.query.combined else "separate",
        "filters": filters,
    }


@transaction.atomic
def save_report(actor: User, organization: Organization, data: Mapping[str, Any]) -> SavedReport:
    code = data["report"]
    definition_of(code)
    if SavedReport.objects.for_org(organization).filter(user=actor).count() >= MAX_SAVED:
        raise invalid(
            "name", "You have saved as many reports as allowed.", "আপনি সর্বোচ্চ সংখ্যক প্রতিবেদন সংরক্ষণ করেছেন।"
        )
    params = _checked(actor, organization, code, data)
    try:
        with transaction.atomic():
            saved = SavedReport.objects.create(
                organization=organization, user=actor, report_code=code, name=data["name"], params=params,
                created_by=actor, updated_by=actor,
            )  # fmt: skip
    except IntegrityError:
        raise _taken() from None
    audit.record(actor, "analytics.saved_report.created", saved, {"name": [None, saved.name]})
    return saved


@transaction.atomic
def delete_saved_report(actor: User, organization: Organization, pk: uuid.UUID) -> None:
    saved = SavedReport.objects.for_org(organization).filter(pk=pk, user=actor).first()
    if saved is None:
        raise NotFoundError()
    audit.record(actor, "analytics.saved_report.deleted", saved, {"name": [saved.name, None]})
    saved.delete()


def ensure_may_manage(actor: User, organization: Organization) -> None:
    if not rbac.effective_scope(actor, organization, MANAGE).everything:
        raise PermissionDeniedError(
            "This needs the permission for the whole organization.",
            message_bn="এর জন্য পুরো প্রতিষ্ঠানের অনুমতি প্রয়োজন।",
            code="scope_too_narrow",
        )


def access_matrix(organization: Organization, code: str) -> list[dict[str, Any]]:
    definition = definition_of(code)
    rows = access_rows(organization)
    found = []
    for role in rbac.roles(organization).filter(is_active=True).order_by("code"):
        actions = actions_of(definition, role, rows)
        found.append(
            {
                "role": str(role.pk),
                "role_code": role.code,
                "name_en": role.name_en,
                "name_bn": role.name_bn,
                "actions": [a for a in ReportAction.values if a in actions],
                "is_default": (role.pk, code) not in rows,
            }
        )
    return found


@transaction.atomic
def set_access(
    actor: User, organization: Organization, code: str, role_id: uuid.UUID, actions: Collection[str]
) -> None:
    ensure_may_manage(actor, organization)
    definition_of(code)
    role = rbac.roles(organization).filter(pk=role_id, is_active=True).first()
    if role is None:
        raise NotFoundError()
    wanted = set(actions)
    if wanted and ReportAction.VIEW not in wanted:
        raise invalid("actions", "Exporting needs viewing.", "রপ্তানি করতে দেখার অনুমতি লাগে।")
    before = actions_of(definition_of(code), role, access_rows(organization))
    row, _ = ReportRoleAccess.objects.update_or_create(
        organization=organization,
        role=role,
        report_code=code,
        defaults={f"can_{a}": a in wanted for a in ReportAction.values} | {"updated_by": actor},
        create_defaults={f"can_{a}": a in wanted for a in ReportAction.values}
        | {"created_by": actor, "updated_by": actor},
    )
    audit.record(
        actor,
        "analytics.report_access.changed",
        row,
        {code: [sorted(before), sorted(wanted)], "role": [None, role.code]},
    )
