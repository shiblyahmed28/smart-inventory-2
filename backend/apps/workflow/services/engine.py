"""Running an approval (9.1): start, act, withdraw, remind.

Lock order: the document (its type's `load`) first, then the instance, so two clicks cannot both move one approval on
and an edit of the draft cannot slip between."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from core.accounts import selectors as accounts
from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.exceptions import (
    ConflictError,
    InvalidState,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
)
from core.organizations import selectors as organizations
from core.organizations.models import Organization
from core.rbac import selectors as rbac
from core.settings_registry import selectors as settings_selectors

from .. import registry, selectors
from ..models import (
    ActionKind,
    ApprovalAction,
    ApprovalInstance,
    ApprovalWorkflow,
    InstanceStatus,
    StepMode,
)
from .design import ensure_defaults, ensure_may_manage, invalid

SELF_APPROVAL = "workflow.allow_self_approval"


def _refused(code: str, en: str, bn: str) -> UnprocessableError:
    return UnprocessableError(en, message_bn=bn, code=code)


def _kind(document_type: str) -> registry.DocumentType:
    kind = registry.get(document_type)
    if kind is None:
        raise invalid("document_type", "Unknown kind of document.", "অজানা ধরনের ডকুমেন্ট।")
    return kind


def _load(kind: registry.DocumentType, organization: Organization, document_id: uuid.UUID) -> registry.DocumentInfo:
    info = kind.load(organization, document_id)
    if info is None:
        raise NotFoundError()
    return info


def _setting(organization: Organization, key: str) -> Any:
    return settings_selectors.get(key, org=organization)


def _may_act(
    user: User,
    organization: Organization,
    kind: registry.DocumentType,
    warehouse_id: uuid.UUID,
    org_unit_id: uuid.UUID | None = None,
) -> bool:
    scope = rbac.effective_scope(user, organization, kind.approve_permission)
    by_unit = kind.by_org_unit and org_unit_id is not None and org_unit_id in scope.org_unit_ids
    return scope.granted and (scope.everything or warehouse_id in scope.warehouse_ids or by_unit)


def self_approval_error() -> UnprocessableError:
    return _refused(
        "second_person_required",
        "Another person has to approve what you wrote.",
        "আপনি যা লিখেছেন তা অন্য একজনকে অনুমোদন করতে হবে।",
    )


# ---------------------------------------------------------------- who approves
def _requester_unit(organization: Organization, requester_id: uuid.UUID | None) -> Any:
    if requester_id is None:
        return None
    employee = accounts.employees_of(organization).filter(user_id=requester_id, is_active=True).first()
    return employee.org_unit if employee else None


def _head_of(
    organization: Organization, org_unit_id: uuid.UUID | None, requester_id: uuid.UUID | None
) -> uuid.UUID | None:
    """The head of the unit the document is for, else of the requester's own unit."""
    unit = organizations.org_units(organization).filter(pk=org_unit_id).first() if org_unit_id else None
    unit = unit or _requester_unit(organization, requester_id)
    return unit.head_user_id if unit else None


def _holders(
    organization: Organization,
    kind: registry.DocumentType,
    warehouse_id: uuid.UUID,
    org_unit_id: uuid.UUID | None,
) -> set[uuid.UUID]:
    """Members who may approve this kind of document in this warehouse."""
    ids = rbac.assignments(organization).filter(is_active=True).values_list("user_id", flat=True).distinct()
    members = selectors.active_members(organization, list(ids))
    return {
        u.pk for u in User.objects.filter(pk__in=members) if _may_act(u, organization, kind, warehouse_id, org_unit_id)
    }


def _resolve(
    organization: Organization,
    kind: registry.DocumentType,
    step: dict[str, Any],
    warehouse_id: uuid.UUID,
    requester_id: uuid.UUID | None,
    excluded: set[uuid.UUID],
    org_unit_id: uuid.UUID | None = None,
    document_type: str = "",
    document_id: uuid.UUID | None = None,
) -> list[str]:
    """The people of one step: those named, those of the named roles, the requester's head and/or every holder of the
    approval permission, kept only when they are active members who may approve in this warehouse."""
    found = {uuid.UUID(x) for x in step["users"]}
    for role_id in step["roles"]:
        found.update(rbac.user_ids_with_role(organization, uuid.UUID(role_id)))
    if step["head"]:
        head = _head_of(organization, org_unit_id, requester_id)
        if head is not None:
            found.add(head)
    if step["holders"]:
        found |= _holders(organization, kind, warehouse_id, org_unit_id)
    named = registry.resolver(step.get("resolver", ""))  # a resolver no longer installed names nobody
    if named is not None:
        context = registry.ResolveContext(
            organization, document_type or kind.code, document_id, warehouse_id, requester_id, org_unit_id
        )
        found.update(named.resolve(context))
    members = selectors.active_members(organization, found - excluded)
    return sorted(
        str(u.pk)
        for u in User.objects.filter(pk__in=members)
        if _may_act(u, organization, kind, warehouse_id, org_unit_id)
    )


def _excluded(organization: Organization, requester_id: uuid.UUID | None, authors: Any) -> set[uuid.UUID]:
    if _setting(organization, SELF_APPROVAL):
        return set()
    return {x for x in (*authors, requester_id) if x is not None}


def _needed(step: dict[str, Any]) -> int:
    if step["mode"] == StepMode.ALL_REQUIRED:
        return len(step["approvers"])
    return int(step["n"]) if step["mode"] == StepMode.MIN_N_OF_M else 1


def _approved_by(instance: ApprovalInstance, index: int) -> set[uuid.UUID]:
    rows = ApprovalAction.objects.filter(instance=instance, step=index, action=ActionKind.APPROVE)
    return set(rows.values_list("actor_id", flat=True))


def _satisfied(instance: ApprovalInstance, index: int) -> bool:
    step, done = instance.steps[index], _approved_by(instance, index)
    if step["mode"] == StepMode.ALL_REQUIRED:
        return bool(step["approvers"]) and {uuid.UUID(x) for x in step["approvers"]} <= done
    return len(done) >= _needed(step)


def _waiting(instance: ApprovalInstance) -> list[uuid.UUID]:
    step = instance.steps[instance.current_step]
    done = _approved_by(instance, instance.current_step)
    return [x for x in (uuid.UUID(a) for a in step["approvers"]) if x not in done]


def _reresolve(instance: ApprovalInstance, organization: Organization, kind: registry.DocumentType) -> None:
    """Follow the roles as they are now, when the organization says so."""
    if not _setting(organization, "workflow.reresolve_approvers") or instance.warehouse_id is None:
        return
    excluded = _excluded(organization, instance.requester_id, instance.authors)
    for index in range(instance.current_step, len(instance.steps)):
        step = instance.steps[index]
        found = _resolve(
            organization,
            kind,
            step,
            instance.warehouse_id,
            instance.requester_id,
            excluded,
            instance.org_unit_id,
            instance.document_type,
            instance.document_id,
        )
        step["approvers"] = found
    instance.waiting_on = _waiting(instance)
    instance.save()


# ---------------------------------------------------------------- start
def _matches(workflow: ApprovalWorkflow, organization: Organization, info: registry.DocumentInfo) -> bool:
    wanted = workflow.conditions
    if "min_value" in wanted and info.value is not None and info.value < Decimal(wanted["min_value"]):
        return False
    if "warehouse_ids" in wanted and str(info.warehouse_id) not in wanted["warehouse_ids"]:
        return False
    if "category_ids" in wanted and not {str(x) for x in info.category_ids} & set(wanted["category_ids"]):
        return False
    if "org_unit_ids" in wanted:
        theirs = _requester_unit(organization, info.requester_id)
        unit_id = info.org_unit_id or (theirs.pk if theirs else None)  # the unit the document is for
        if unit_id is None or str(unit_id) not in wanted["org_unit_ids"]:
            return False
    return True


def match(organization: Organization, document_type: str, info: registry.DocumentInfo) -> ApprovalWorkflow | None:
    ensure_defaults(organization, document_type)
    rows = selectors.workflows(organization).filter(document_type=document_type, is_active=True)
    return next((w for w in rows.order_by("priority", "id") if _matches(w, organization, info)), None)


def _announce(instance: ApprovalInstance) -> None:
    for user_id in instance.waiting_on:
        events.publish(
            "approval.requested", organization_id=instance.organization_id, instance_id=instance.pk, user_id=user_id
        )


def _complete(actor: User | None, instance: ApprovalInstance, status: str, comment: str = "") -> None:
    instance.status, instance.completed_at, instance.waiting_on = status, timezone.now(), []
    instance.updated_by = actor
    instance.save()
    audit.record(actor, f"workflow.approval.{status.lower()}", instance, {"status": ["PENDING", status]})
    kind = registry.get(instance.document_type)
    if instance.requester_id and status != InstanceStatus.CANCELLED and (kind is None or kind.announces_outcome):
        events.publish(
            "approval.completed",
            organization_id=instance.organization_id,
            instance_id=instance.pk,
            user_id=instance.requester_id,
            comment=comment,
        )


@transaction.atomic
def start(actor: User, organization: Organization, document_type: str, document_id: uuid.UUID) -> ApprovalInstance:
    """Ask for approval of the draft as it is now; an approval already waiting for this version is returned."""
    kind = _kind(document_type)
    info = _load(kind, organization, document_id)
    if not info.open_for_approval:
        raise InvalidState()
    waiting = selectors.pending(organization, document_type, document_id)
    if waiting is not None:
        if waiting.document_version == info.version:
            return waiting
        _complete(actor, waiting, InstanceStatus.CANCELLED)

    instance = ApprovalInstance(
        organization=organization, document_type=document_type, document_id=document_id,
        document_number=info.number or info.title, document_version=info.version, warehouse_id=info.warehouse_id,
        requester_id=info.requester_id, org_unit_id=info.org_unit_id, authors=sorted(info.authors),
        created_by=actor, updated_by=actor,
        reminded_at=timezone.now(),
    )  # fmt: skip
    workflow = match(organization, document_type, info)
    if workflow is None and not (info.extra_steps and _setting(organization, kind.auto_approve_setting)):
        if not _setting(organization, kind.auto_approve_setting):
            raise _refused("no_approval_workflow", "No approval chain fits this document.", "কোনো অনুমোদন ধাপ মেলেনি।")
        instance.save()
        _complete(actor, instance, InstanceStatus.APPROVED)
        kind.on_approved(actor, organization, document_id, "")
        return instance

    instance.workflow = workflow
    steps = _applying(organization, kind, workflow, info) if workflow else []
    steps += [_extra(len(steps) + n, role_id) for n, role_id in enumerate(info.extra_steps, start=1)]
    excluded = _excluded(organization, info.requester_id, info.authors)
    for order, step in enumerate(steps, start=1):
        step["order"] = order
        step["approvers"] = _resolve(
            organization,
            kind,
            step,
            info.warehouse_id,
            info.requester_id,
            excluded,
            info.org_unit_id,
            document_type,
            document_id,
        )
        if not step["approvers"] or len(step["approvers"]) < _needed(step):
            raise _refused(
                "no_approver",
                f"Step {step['order']} has too few people who may approve this document.",
                f"ধাপ {step['order']}-এ এই ডকুমেন্ট অনুমোদনের মতো যথেষ্ট লোক নেই।",
            )
        instance.steps.append(step)
    instance.waiting_on = [uuid.UUID(x) for x in instance.steps[0]["approvers"]]
    instance.save()
    audit.record(actor, "workflow.approval.requested", instance, {"status": [None, "PENDING"]})
    _announce(instance)
    return instance


@transaction.atomic
def submit(actor: User, organization: Organization, document_type: str, document_id: uuid.UUID) -> ApprovalInstance:
    """`start` asked for by a person: they must hold the right to write that kind of document in its warehouse."""
    kind = _kind(document_type)
    scope = rbac.effective_scope(actor, organization, kind.submit_permission)
    if not scope.granted:
        raise PermissionDeniedError()
    info = _load(kind, organization, document_id)
    if not scope.everything and info.warehouse_id not in scope.warehouse_ids:
        raise NotFoundError()
    return start(actor, organization, document_type, document_id)


@transaction.atomic
def approve_now(
    actor: User, organization: Organization, document_type: str, document_id: uuid.UUID
) -> ApprovalInstance:
    """The document's own "approve": ask if nobody has, then give the caller's yes. What the caller wrote is refused
    before anything is asked, so the refusal names the right reason."""
    kind = _kind(document_type)
    info = _load(kind, organization, document_id)
    if actor.pk in _excluded(organization, info.requester_id, info.authors):
        raise self_approval_error()
    instance = start(actor, organization, document_type, document_id)
    if instance.status != InstanceStatus.PENDING:
        return instance
    return act(actor, organization, instance.pk, ActionKind.APPROVE)


# ---------------------------------------------------------------- preview
@transaction.atomic
def preview(
    actor: User, organization: Organization, document_type: str, sample: registry.DocumentInfo
) -> tuple[ApprovalWorkflow | None, bool, list[dict[str, Any]]]:
    """Who would approve a document like this one: the chain that matches (or None), whether it would then be approved
    at once, and the steps with their people. Nothing is asked of anyone."""
    ensure_may_manage(actor, organization)
    kind = _kind(document_type)
    workflow = match(organization, document_type, sample)
    if workflow is None:
        return None, bool(_setting(organization, kind.auto_approve_setting)), []
    excluded = _excluded(organization, sample.requester_id, sample.authors)
    steps = []
    for order, step in enumerate(_applying(organization, kind, workflow, sample), start=1):
        step["order"] = order
        step["approvers"] = _resolve(
            organization, kind, step, sample.warehouse_id, sample.requester_id, excluded, sample.org_unit_id
        )
        steps.append(step)
    return workflow, False, steps


def _extra(order: int, role_id: uuid.UUID) -> dict[str, Any]:
    return {
        "order": order, "mode": StepMode.ANY_ONE, "n": 1, "roles": [str(role_id)], "users": [],
        "head": False, "holders": False, "resolver": "",
    }  # fmt: skip


def _steps_of(workflow: ApprovalWorkflow) -> list[dict[str, Any]]:
    return [
        {
            "order": row.order,
            "mode": row.mode,
            "n": row.min_approvals,
            "roles": [str(x.role_id) for x in row.roles.all()],
            "users": [str(x.user_id) for x in row.users.all()],
            "head": row.org_unit_head,
            "holders": row.permission_holders,
            "resolver": row.resolver,
            "optional": row.optional,
            "min_amount": row.min_amount,
            "min_qty_factor": row.min_qty_factor,
        }
        for row in workflow.steps.all()
    ]


def _reached(step: dict[str, Any], info: registry.DocumentInfo) -> bool:
    """A step with no threshold always applies. With thresholds, meeting any one is enough, and what is not known
    counts as met: a missing cost or limit must not remove an approver."""
    amount, factor = step["min_amount"], step["min_qty_factor"]
    if amount is None and factor is None:
        return True
    by_value = amount is not None and (info.value is None or info.value >= amount)
    by_quantity = factor is not None and (info.qty_ratio is None or info.qty_ratio >= factor)
    return by_value or by_quantity


def _applying(
    organization: Organization,
    kind: registry.DocumentType,
    workflow: ApprovalWorkflow,
    info: registry.DocumentInfo,
) -> list[dict[str, Any]]:
    """The chain's steps for this document: thresholds reached, and the optional step only where it is switched on."""
    wanted = settings_selectors.get(kind.optional_step_setting, org=organization, warehouse=info.warehouse_id)
    steps = [s for s in _steps_of(workflow) if _reached(s, info) and (wanted or not s["optional"])]
    for step in steps:  # the instance keeps who approves, not why the step is there
        del step["optional"], step["min_amount"], step["min_qty_factor"]
    return steps


def needed(step: dict[str, Any]) -> int:
    return _needed(step)


# ---------------------------------------------------------------- act
def _found(organization: Organization, pk: uuid.UUID) -> ApprovalInstance:
    instance = ApprovalInstance.objects.for_org(organization).filter(pk=pk).first()
    if instance is None:
        raise NotFoundError()
    return instance


@transaction.atomic
def act(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    action: str,
    comment: str = "",
    delegate_to: uuid.UUID | None = None,
) -> ApprovalInstance:
    """One approver's answer. Approving twice counts once; reject, return and delegate are final for the answer."""
    seen = _found(organization, pk)
    kind = _kind(seen.document_type)
    info = kind.load(organization, seen.document_id)  # the document first, then the instance
    instance = ApprovalInstance.objects.select_for_update().get(pk=seen.pk)

    if not rbac.effective_scope(actor, organization, kind.approve_permission).granted:
        raise PermissionDeniedError()
    if instance.warehouse_id is None or not _may_act(
        actor, organization, kind, instance.warehouse_id, instance.org_unit_id
    ):
        raise NotFoundError()
    if instance.status != InstanceStatus.PENDING:
        raise InvalidState("This approval is finished.", message_bn="এই অনুমোদন শেষ হয়ে গেছে।")
    if info is None or not info.open_for_approval or info.version != instance.document_version:
        raise ConflictError(
            "The document changed since approval was asked for. Submit it again.",
            message_bn="অনুমোদন চাওয়ার পর ডকুমেন্টটি বদলেছে। আবার জমা দিন।",
            code="document_changed",
        )
    if actor.pk in _excluded(organization, instance.requester_id, instance.authors):
        raise self_approval_error()
    _reresolve(instance, organization, kind)
    index = instance.current_step
    step = instance.steps[index]
    if action == ActionKind.APPROVE and actor.pk in _approved_by(instance, index):
        return instance
    if str(actor.pk) not in step["approvers"]:
        raise PermissionDeniedError(
            "You are not one of the approvers of this step.", message_bn="এই ধাপের অনুমোদনকারীদের মধ্যে আপনি নেই।"
        )
    comment = comment.strip()
    if action in (ActionKind.REJECT, ActionKind.RETURN) and not comment:
        raise invalid("comment", "Say why.", "কারণ লিখুন।", "required")

    target = None
    if action == ActionKind.DELEGATE:
        target = _delegate(organization, kind, instance, actor, delegate_to)
    ApprovalAction.objects.create(
        organization=organization, instance=instance, step=index, actor=actor, action=action, comment=comment,
        delegated_to=target, created_by=actor, updated_by=actor,
    )  # fmt: skip
    audit.record(actor, f"workflow.approval.{action.lower()}", instance, {"step": [None, index + 1]})

    if action == ActionKind.REJECT:
        _complete(actor, instance, InstanceStatus.REJECTED, comment)
        kind.on_rejected(actor, organization, instance.document_id, comment)
    elif action == ActionKind.RETURN:
        _complete(actor, instance, InstanceStatus.RETURNED, comment)
        kind.on_returned(actor, organization, instance.document_id, comment)
    elif action == ActionKind.DELEGATE:
        assert target is not None
        step["approvers"] = sorted({str(target.pk) if a == str(actor.pk) else a for a in step["approvers"]})
        instance.waiting_on = _waiting(instance)
        instance.save()
        events.publish(
            "approval.requested", organization_id=organization.pk, instance_id=instance.pk, user_id=target.pk
        )
    elif not _satisfied(instance, index):
        instance.waiting_on = _waiting(instance)
        instance.save()
    elif index + 1 < len(instance.steps):
        instance.current_step = index + 1
        instance.waiting_on = _waiting(instance)
        instance.reminded_at = timezone.now()
        instance.save()
        _announce(instance)
    else:
        _complete(actor, instance, InstanceStatus.APPROVED, comment)
        kind.on_approved(actor, organization, instance.document_id, comment)
    return instance


def delegates(actor: User, organization: Organization, pk: uuid.UUID) -> list[User]:
    """Who the actor may hand this approval to: empty while delegation is off. For the approvers of the open step."""
    instance = _found(organization, pk)
    kind = _kind(instance.document_type)
    if not rbac.effective_scope(actor, organization, kind.approve_permission).granted:
        raise PermissionDeniedError()
    if instance.warehouse_id is None or not _may_act(
        actor, organization, kind, instance.warehouse_id, instance.org_unit_id
    ):
        raise NotFoundError()
    if instance.status != InstanceStatus.PENDING:
        return []
    step = instance.steps[instance.current_step]
    if str(actor.pk) not in step["approvers"]:
        raise PermissionDeniedError()
    if not _setting(organization, "workflow.allow_delegation"):
        return []
    excluded = _excluded(organization, instance.requester_id, instance.authors) | {actor.pk}
    able = _holders(organization, kind, instance.warehouse_id, instance.org_unit_id) - excluded
    able -= {uuid.UUID(x) for x in step["approvers"]}
    return list(User.objects.filter(pk__in=able, is_active=True).order_by("display_name", "username"))


def _delegate(
    organization: Organization,
    kind: registry.DocumentType,
    instance: ApprovalInstance,
    actor: User,
    target_id: uuid.UUID | None,
) -> User:
    if not _setting(organization, "workflow.allow_delegation"):
        raise _refused("delegation_off", "Delegation is not allowed here.", "এখানে দায়িত্ব হস্তান্তর অনুমোদিত নয়।")
    excluded = _excluded(organization, instance.requester_id, instance.authors) | {actor.pk}
    step = instance.steps[instance.current_step]
    target = None
    free = target_id is not None and target_id not in excluded and str(target_id) not in step["approvers"]
    if target_id is not None and free and selectors.active_members(organization, [target_id]):
        target = User.objects.get(pk=target_id)
    assert instance.warehouse_id is not None
    if target is None or not _may_act(target, organization, kind, instance.warehouse_id, instance.org_unit_id):
        raise invalid(
            "delegate_to", "This person cannot approve this document.", "এই ব্যক্তি এই ডকুমেন্ট অনুমোদন করতে পারবেন না।"
        )
    return target


@transaction.atomic
def withdraw(actor: User | None, organization: Organization, document_type: str, document_id: uuid.UUID) -> None:
    """The document was changed or cancelled: a waiting approval of it is taken back."""
    rows = ApprovalInstance.objects.for_org(organization).select_for_update()
    for instance in rows.filter(document_type=document_type, document_id=document_id, status=InstanceStatus.PENDING):
        _complete(actor, instance, InstanceStatus.CANCELLED)


def remind(now: Any = None) -> int:
    """Tell the approvers again about what has waited `workflow.reminder_hours` or longer."""
    now = now or timezone.now()
    told = 0
    for organization in organizations.active_organizations():
        hours = _setting(organization, "workflow.reminder_hours")
        if not hours:
            continue
        due = ApprovalInstance.objects.for_org(organization).filter(
            status=InstanceStatus.PENDING, reminded_at__lte=now - timedelta(hours=hours)
        )
        for pk in list(due.values_list("pk", flat=True)):
            with transaction.atomic():
                instance = ApprovalInstance.objects.select_for_update().get(pk=pk)
                if instance.status != InstanceStatus.PENDING:
                    continue
                _reresolve(instance, organization, _kind(instance.document_type))
                instance.reminded_at = now
                instance.save()
                _announce(instance)
                told += 1
    return told


def may_approve(user: User, organization: Organization, requisition: Any) -> bool:
    """Whether the person holds the right to approve this requisition now."""
    return _may_act(user, organization, _kind("requisition"), requisition.warehouse_id, requisition.org_unit_id)
