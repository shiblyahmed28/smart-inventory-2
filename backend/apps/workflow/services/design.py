"""Approval chains: what has to say yes, and who (9.1)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import connection, transaction

from apps.masterdata import selectors as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError, PermissionDeniedError, ValidationFailed
from core.organizations import selectors as organizations
from core.organizations.models import Organization
from core.rbac import selectors as rbac

from .. import registry, selectors
from ..models import ApprovalStep, ApprovalStepRole, ApprovalStepUser, ApprovalWorkflow, StepMode

MANAGE = "workflow.approval.manage"
CONDITIONS = ("min_value", "category_ids", "warehouse_ids", "org_unit_ids")
MAX_STEPS = 10


def invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def ensure_may_manage(actor: User, organization: Organization) -> None:
    """A chain decides for every warehouse, so designing one needs the permission for the whole organization."""
    if not rbac.effective_scope(actor, organization, MANAGE).everything:
        raise PermissionDeniedError(
            "You may design approval chains only for the whole organization.",
            message_bn="অনুমোদন ধাপ নির্ধারণে পুরো প্রতিষ্ঠানের অনুমতি লাগে।",
        )


def ensure_defaults(organization: Organization, document_type: str) -> None:
    """The first time a kind of document with a built-in step is met, give the organization that one-step chain, as an
    ordinary chain it may change or switch off (switched off is not "none": no second one is made)."""
    kind = registry.get(document_type)
    if kind is None or not kind.default_step:
        return
    with transaction.atomic(), connection.cursor() as cursor:  # two first approvals at once make one chain
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"chain:{organization.pk}:{document_type}"]
        )
        _ensure_chain(organization, document_type, kind)


def _ensure_chain(organization: Organization, document_type: str, kind: registry.DocumentType) -> None:
    if ApprovalWorkflow.objects.for_org(organization).filter(document_type=document_type).exists():
        return
    workflow = ApprovalWorkflow.objects.create(
        organization=organization, document_type=document_type, name_en=f"{kind.name_en} approval",
        name_bn=f"{kind.name_bn} অনুমোদন", priority=1000,
    )  # fmt: skip
    ApprovalStep.objects.create(organization=organization, workflow=workflow, order=1, permission_holders=True)


def _ids(value: Any, field: str) -> list[uuid.UUID]:
    try:
        return list(dict.fromkeys(uuid.UUID(str(x)) for x in value or ()))
    except (ValueError, TypeError):
        raise invalid(field, "Not a list of ids.", "আইডির তালিকা নয়।") from None


def _all_known(ids: Sequence[uuid.UUID], rows: Any, field: str) -> None:
    if ids and rows.filter(pk__in=ids).count() != len(ids):
        raise invalid(field, "Not found.", "পাওয়া যায়নি।", "not_found")


def _conditions(organization: Organization, raw: Mapping[str, Any]) -> dict[str, Any]:
    if set(raw) - set(CONDITIONS):
        raise invalid("conditions", "Unknown condition.", "অজানা শর্ত।")
    kept: dict[str, Any] = {}
    if raw.get("min_value") not in (None, ""):
        try:
            value = Decimal(str(raw["min_value"]))
        except InvalidOperation:
            raise invalid("conditions.min_value", "Not an amount.", "পরিমাণ নয়।") from None
        if not value.is_finite() or value < 0:
            raise invalid("conditions.min_value", "Not an amount.", "পরিমাণ নয়।")
        kept["min_value"] = str(value)
    for key, rows in (
        ("category_ids", masterdata.categories(organization)),
        ("warehouse_ids", warehouses.warehouses(organization)),
        ("org_unit_ids", organizations.org_units(organization)),
    ):
        if ids := _ids(raw.get(key), f"conditions.{key}"):
            _all_known(ids, rows, f"conditions.{key}")
            kept[key] = [str(x) for x in ids]
    return kept


def _conditional(step: Mapping[str, Any]) -> bool:
    return bool(step.get("optional") or step.get("min_amount") is not None or step.get("min_qty_factor") is not None)


def _decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:f}"


def _write_steps(organization: Organization, workflow: ApprovalWorkflow, steps: Sequence[Mapping[str, Any]]) -> None:
    if not 1 <= len(steps) <= MAX_STEPS:
        raise invalid("steps", f"A chain has 1 to {MAX_STEPS} steps.", "ধাপ ১ থেকে ১০টি।")
    if all(_conditional(x) for x in steps):  # else some documents would have nobody left to ask
        raise invalid(
            "steps",
            "At least one step must apply to every document: no threshold and not optional.",
            "অন্তত একটি ধাপ সব ডকুমেন্টে প্রযোজ্য হতে হবে: কোনো সীমা ছাড়া ও ঐচ্ছিক নয়।",
        )
    for order, step in enumerate(steps, start=1):
        field = f"steps[{order - 1}]"
        mode = step.get("mode", StepMode.ANY_ONE)
        least = step.get("min_approvals") or 1
        roles = _ids(step.get("roles"), f"{field}.roles")
        users = _ids(step.get("users"), f"{field}.users")
        head, holders = bool(step.get("org_unit_head")), bool(step.get("permission_holders"))
        resolver = str(step.get("resolver") or "")
        if resolver and registry.resolver(resolver) is None:
            raise invalid(
                f"{field}.resolver", "Unknown way of choosing approvers.", "অনুমোদনকারী বাছাইয়ের অজানা উপায়।"
            )
        optional = bool(step.get("optional"))
        if optional and order != 1:
            raise invalid(
                f"{field}.optional", "Only the first step can be optional.", "শুধু প্রথম ধাপ ঐচ্ছিক হতে পারে।"
            )
        if not (roles or users or head or holders or resolver):
            raise invalid(f"{field}.users", "Say who approves this step.", "এই ধাপে কে অনুমোদন দেবেন তা বলুন।")
        _all_known(roles, rbac.roles(organization), f"{field}.roles")
        if set(users) - selectors.active_members(organization, users):
            raise invalid(f"{field}.users", "Not found.", "পাওয়া যায়নি।", "not_found")
        made = ApprovalStep.objects.create(
            organization=organization, workflow=workflow, order=order, mode=mode, min_approvals=least,
            org_unit_head=head, permission_holders=holders, resolver=resolver, optional=optional,
            min_amount=step.get("min_amount"), min_qty_factor=step.get("min_qty_factor"),
        )  # fmt: skip
        ApprovalStepRole.objects.bulk_create(
            [ApprovalStepRole(organization=organization, step=made, role_id=x) for x in roles]
        )
        ApprovalStepUser.objects.bulk_create(
            [ApprovalStepUser(organization=organization, step=made, user_id=x) for x in users]
        )


def _summary(workflow: ApprovalWorkflow) -> dict[str, Any]:
    return {
        "name": workflow.name_en,
        "priority": workflow.priority,
        "conditions": workflow.conditions,
        "is_active": workflow.is_active,
        "steps": [
            {
                "mode": s.mode,
                "min_approvals": s.min_approvals,
                "org_unit_head": s.org_unit_head,
                "permission_holders": s.permission_holders,
                "resolver": s.resolver,
                "optional": s.optional,
                "min_amount": _decimal_text(s.min_amount),
                "min_qty_factor": _decimal_text(s.min_qty_factor),
                "roles": sorted(str(x.role_id) for x in s.roles.all()),
                "users": sorted(str(x.user_id) for x in s.users.all()),
            }
            for s in ApprovalStep.objects.filter(workflow=workflow).prefetch_related("roles", "users")
        ],
    }


def _record(actor: User, action: str, workflow: ApprovalWorkflow, before: dict[str, Any]) -> None:
    after = _summary(workflow)
    changes = {key: [before.get(key), value] for key, value in after.items() if before.get(key) != value}
    audit.record(actor, f"workflow.approval_workflow.{action}", workflow, changes)


def _type(code: str) -> str:
    if registry.get(code) is None:
        raise invalid("document_type", "Unknown kind of document.", "অজানা ধরনের ডকুমেন্ট।")
    return code


@transaction.atomic
def create_workflow(actor: User, organization: Organization, data: Mapping[str, Any]) -> ApprovalWorkflow:
    ensure_may_manage(actor, organization)
    workflow = ApprovalWorkflow.objects.create(
        organization=organization, document_type=_type(data["document_type"]), name_en=data["name_en"],
        name_bn=data.get("name_bn", ""), priority=data.get("priority", 100),
        conditions=_conditions(organization, data.get("conditions") or {}), created_by=actor, updated_by=actor,
    )  # fmt: skip
    _write_steps(organization, workflow, data["steps"])
    _record(actor, "created", workflow, {})
    return workflow


def _locked(organization: Organization, pk: uuid.UUID) -> ApprovalWorkflow:
    workflow = ApprovalWorkflow.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if workflow is None:
        raise NotFoundError()
    return workflow


@transaction.atomic
def update_workflow(
    actor: User, organization: Organization, pk: uuid.UUID, if_match: str | None, data: Mapping[str, Any]
) -> ApprovalWorkflow:
    """The kind of document never changes. Approvals already waiting keep the steps they started with."""
    ensure_may_manage(actor, organization)
    workflow = _locked(organization, pk)
    workflow.check_if_match(if_match)
    before = _summary(workflow)
    for name in ("name_en", "name_bn", "priority"):
        if name in data:
            setattr(workflow, name, data[name])
    if "conditions" in data:
        workflow.conditions = _conditions(organization, data["conditions"] or {})
    workflow.updated_by = actor
    workflow.save()
    if "steps" in data:
        workflow.steps.all().delete()
        _write_steps(organization, workflow, data["steps"])
    _record(actor, "updated", workflow, before)
    return workflow


@transaction.atomic
def set_active(actor: User, organization: Organization, pk: uuid.UUID, active: bool) -> ApprovalWorkflow:
    ensure_may_manage(actor, organization)
    workflow = _locked(organization, pk)
    before = _summary(workflow)
    workflow.is_active, workflow.updated_by = active, actor
    workflow.save()
    _record(actor, "reactivated" if active else "deactivated", workflow, before)
    return workflow
