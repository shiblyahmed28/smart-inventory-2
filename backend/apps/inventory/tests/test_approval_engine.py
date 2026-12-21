"""The approval engine (9.1) on transfers, the simplest document with approval."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.db import connections
from django.utils import timezone

from apps.masterdata import services as md
from apps.warehouses import services as wh
from apps.workflow import selectors
from apps.workflow.models import ApprovalAction, ApprovalInstance, ApprovalWorkflow, InstanceStatus
from apps.workflow.services import design, engine
from core.accounts.models import Employee
from core.audit.models import AuditLog
from core.common.exceptions import (
    InvalidState,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
    ValidationFailed,
)
from core.notifications.models import Notification
from core.notifications.services import ensure_default_rules
from core.organizations.services import create_org_unit
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import client_for, grant
from core.rbac.models import RoleAssignment
from core.settings_registry import services as settings_services

from ..models import InventoryBalance, StockTransfer, TransferState
from ..services import transfers
from .world import build_world

pytestmark = pytest.mark.django_db

APPROVE = "inventory.transfer.approve"
CODES = ["inventory.stock.view", "inventory.transfer.create", APPROVE]


class Site:
    def __init__(self, two_orgs: Any) -> None:
        self.two_orgs = two_orgs
        self.world = build_world(two_orgs.a.user, two_orgs.a.organization)
        w = self.world
        self.other = wh.create_warehouse(w.actor, w.org, {"code": "WH-B", "name_en": "Depot"})
        w.receive(100)
        self.set("inventory.transfer_approval", True)
        self.writer = self.person()
        self.one, self.two, self.three = self.person(), self.person(), self.person()

    def set(self, key: str, value: Any) -> None:
        settings_services.set_value(self.world.actor, key, value, organization=self.world.org)

    def person(self, warehouse: Any = None, codes: list[str] | None = None) -> Any:
        user = self.two_orgs.new_user()
        grant(
            user, self.world.org, codes or CODES, "WAREHOUSES",
            default_warehouses=[(warehouse or self.world.warehouse).pk],
        )  # fmt: skip
        return user

    def transfer(self, qty: int = 10) -> StockTransfer:
        w = self.world
        line = transfers.TransferLine(w.item.pk, Decimal(qty), w.a.pk)
        return transfers.create(self.writer, w.org, w.warehouse.pk, self.other.pk, {}, [line])

    def chain(self, *steps: dict[str, Any], **fields: Any) -> Any:
        data = {"document_type": "transfer", "name_en": "Chain", "priority": 1, "steps": list(steps), **fields}
        return design.create_workflow(self.world.actor, self.world.org, data)

    def submit(self, transfer: StockTransfer) -> ApprovalInstance:
        return engine.submit(self.writer, self.world.org, "transfer", transfer.pk)

    def act(self, user: Any, instance: ApprovalInstance, action: str = "APPROVE", **more: Any) -> ApprovalInstance:
        return engine.act(user, self.world.org, instance.pk, action, **more)

    def state(self, transfer: StockTransfer) -> str:
        transfer.refresh_from_db()
        return transfer.state


@pytest.fixture
def site(two_orgs) -> Site:
    return Site(two_orgs)


def two_of_three(site: Site) -> Any:
    users = [site.one.pk, site.two.pk, site.three.pk]
    return site.chain({"mode": "MIN_N_OF_M", "min_approvals": 2, "users": users})


def test_min_two_of_three_completes_on_the_second_person_and_one_person_counts_once(site):
    two_of_three(site)
    transfer = site.transfer()
    instance = site.submit(transfer)
    site.act(site.one, instance)
    site.act(site.one, instance)  # the same person again
    assert ApprovalAction.objects.filter(instance=instance, action="APPROVE").count() == 1
    assert site.state(transfer) == TransferState.DRAFT
    done = site.act(site.two, instance)
    assert done.status == InstanceStatus.APPROVED and site.state(transfer) == TransferState.APPROVED
    held = InventoryBalance.objects.get(organization=site.world.org, location=site.world.a, item=site.world.item)
    assert held.reserved == 10
    with pytest.raises(InvalidState):
        site.act(site.three, instance)


def test_nobody_approves_their_own_unless_the_organization_allows_it(site):
    site.chain({"users": [site.writer.pk, site.one.pk]})
    transfer = site.transfer()
    instance = site.submit(transfer)
    assert site.writer.pk not in instance.waiting_on
    with pytest.raises(UnprocessableError) as refused:
        site.act(site.writer, instance)
    assert refused.value.code == "second_person_required"
    with pytest.raises(UnprocessableError):
        transfers.approve(site.writer, site.world.org, transfer.pk)
    site.set("workflow.allow_self_approval", True)
    other = site.transfer()
    assert transfers.approve(site.writer, site.world.org, other.pk).state == TransferState.APPROVED


def test_outside_the_warehouse_is_not_found_and_outside_the_list_is_refused(site):
    site.chain({"users": [site.one.pk]})
    instance = site.submit(site.transfer())
    elsewhere = site.person(site.other)
    with pytest.raises(NotFoundError):
        site.act(elsewhere, instance)
    with pytest.raises(PermissionDeniedError):
        site.act(site.two, instance)  # may approve transfers here, but is not asked
    with pytest.raises(PermissionDeniedError):
        site.act(site.person(codes=["inventory.stock.view"]), instance)
    assert client_for(elsewhere, site.world.org).get(f"/api/v1/approvals/{instance.pk}/").status_code == 404


def test_steps_follow_one_another(site):
    site.chain({"users": [site.one.pk]}, {"mode": "ALL_REQUIRED", "users": [site.two.pk, site.three.pk]})
    transfer = site.transfer()
    instance = site.submit(transfer)
    assert instance.waiting_on == [site.one.pk]
    instance = site.act(site.one, instance)
    assert sorted(instance.waiting_on) == sorted([site.two.pk, site.three.pk]) and instance.current_step == 1
    assert site.act(site.two, instance).status == InstanceStatus.PENDING
    assert site.act(site.three, instance).status == InstanceStatus.APPROVED
    assert site.state(transfer) == TransferState.APPROVED


def test_return_leaves_a_draft_with_the_comment_and_reject_cancels(site):
    site.chain({"users": [site.one.pk]})
    transfer = site.transfer()
    instance = site.submit(transfer)
    with pytest.raises(ValidationFailed):
        site.act(site.one, instance, "RETURN")
    returned = site.act(site.one, instance, "RETURN", comment="Add the challan number")
    assert returned.status == InstanceStatus.RETURNED and site.state(transfer) == TransferState.DRAFT
    assert returned.actions.get().comment == "Add the challan number"
    again = site.submit(transfer)
    assert again.pk != instance.pk
    site.act(site.one, again, "REJECT", comment="Not needed")
    assert site.state(transfer) == TransferState.CANCELLED


def test_a_changed_draft_takes_its_approval_back(site):
    site.chain({"users": [site.one.pk]})
    transfer = site.transfer()
    instance = site.submit(transfer)
    transfer.refresh_from_db()
    w = site.world
    transfers.update(
        site.writer, w.org, transfer.pk, transfer.etag, {}, [transfers.TransferLine(w.item.pk, Decimal(50), w.a.pk)]
    )
    instance.refresh_from_db()
    assert instance.status == InstanceStatus.CANCELLED
    with pytest.raises(InvalidState):
        site.act(site.one, instance)


def test_conditions_and_priority_choose_the_chain(site):
    site.chain({"users": [site.one.pk]}, priority=2, name_en="Small")
    big = site.chain({"users": [site.two.pk]}, priority=1, name_en="Big", conditions={"min_value": "100"})
    wh_b = {"warehouse_ids": [str(site.other.pk)]}
    site.chain({"users": [site.three.pk]}, priority=0, name_en="Elsewhere", conditions=wh_b)
    site.world.post("RECEIPT", site.world.line(1, target=site.world.a, unit_cost=Decimal(1000)))
    assert site.submit(site.transfer(50)).workflow_id == big.pk
    assert site.submit(site.transfer(1)).waiting_on == [site.one.pk]


def test_without_a_matching_chain_it_is_refused_unless_told_to_approve(site):
    made = site.chain({"users": [site.one.pk]}, conditions={"warehouse_ids": [str(site.other.pk)]})
    assert made.priority == 1
    transfer = site.transfer()
    with pytest.raises(UnprocessableError) as refused:
        site.submit(transfer)
    assert refused.value.code == "no_approval_workflow"
    site.set("workflow.transfer.auto_approve_if_no_rule", True)
    assert site.submit(transfer).status == InstanceStatus.APPROVED
    assert site.state(transfer) == TransferState.APPROVED


def test_the_built_in_step_is_whoever_may_approve_there(site):
    instance = site.submit(site.transfer())
    assert {site.one.pk, site.two.pk, site.three.pk} <= set(instance.waiting_on)
    assert site.writer.pk not in instance.waiting_on
    assert selectors.workflows(site.world.org).count() == 1
    assert list(selectors.inbox(site.one, site.world.org)) == [instance]
    assert list(selectors.inbox(site.writer, site.world.org)) == []


def test_a_step_nobody_can_take_is_refused(site):
    site.chain({"users": [site.writer.pk]})
    with pytest.raises(UnprocessableError) as refused:
        site.submit(site.transfer())
    assert refused.value.code == "no_approver"


def test_delegation_needs_the_setting_and_a_person_who_may_approve(site):
    site.chain({"users": [site.one.pk]})
    instance = site.submit(site.transfer())
    with pytest.raises(UnprocessableError):
        site.act(site.one, instance, "DELEGATE", delegate_to=site.two.pk)
    site.set("workflow.allow_delegation", True)
    for bad in (site.writer.pk, site.person(site.other).pk, uuid.uuid4(), None):
        with pytest.raises(ValidationFailed):
            site.act(site.one, instance, "DELEGATE", delegate_to=bad)
    instance = site.act(site.one, instance, "DELEGATE", delegate_to=site.two.pk)
    assert instance.waiting_on == [site.two.pk]
    with pytest.raises(PermissionDeniedError):
        site.act(site.one, instance)
    assert site.act(site.two, instance).status == InstanceStatus.APPROVED


def test_the_org_unit_head_and_later_role_changes(site):
    w = site.world
    unit = create_org_unit(w.actor, w.org, {"code": "OPS", "name_en": "Operations", "type": "DEPARTMENT"})
    unit.head_user = site.one
    unit.save(update_fields=["head_user"])
    Employee.objects.create(organization=w.org, employee_no="E-1", name_en="Writer", org_unit=unit, user=site.writer)
    site.chain({"org_unit_head": True})
    assert site.submit(site.transfer()).waiting_on == [site.one.pk]


def test_reminders_after_the_hours_set(site, django_capture_on_commit_callbacks):
    site.chain({"users": [site.one.pk]})
    instance = site.submit(site.transfer())
    later = timezone.now() + timedelta(hours=25)
    assert engine.remind(timezone.now()) == 0
    assert engine.remind(later) == 1
    assert engine.remind(later) == 0  # not again until another day has passed
    site.set("workflow.reminder_hours", 0)
    assert engine.remind(later + timedelta(days=9)) == 0
    instance.refresh_from_db()
    assert instance.status == InstanceStatus.PENDING


def test_the_approver_is_told_and_later_the_requester(site, django_capture_on_commit_callbacks):
    ensure_default_rules(site.world.org)
    site.chain({"users": [site.one.pk]})
    with django_capture_on_commit_callbacks(execute=True):
        instance = site.submit(site.transfer())
    (asked,) = Notification.objects.filter(event_type="approval.requested")
    assert asked.user_id == site.one.pk and instance.document_number in asked.title
    with django_capture_on_commit_callbacks(execute=True):
        site.act(site.one, instance)
    told = Notification.objects.get(event_type="approval.completed")
    assert told.user_id == site.writer.pk


# ---------------------------------------------------------------- added by the phase 9 audit
@pytest.mark.parametrize("setting", [False, True])
def test_waiting_approvals_follow_role_changes_only_when_told_to(site, setting):
    site.set("workflow.reresolve_approvers", setting)
    w = site.world
    holder = grant(site.two_orgs.new_user(), w.org, CODES, "WAREHOUSES", default_warehouses=[w.warehouse.pk])
    site.chain({"roles": [holder.role.pk]})
    instance = site.submit(site.transfer())
    late = site.two_orgs.new_user()
    make_member(late, w.org)
    RoleAssignment.objects.create(organization=w.org, user=late, role=holder.role, scope_mode="INHERIT")
    if setting:
        assert site.act(late, instance).status == InstanceStatus.APPROVED
    else:
        with pytest.raises(PermissionDeniedError):
            site.act(late, instance)


def test_chains_match_by_category_and_org_unit(site):
    w = site.world
    unit = create_org_unit(w.actor, w.org, {"code": "OPS", "name_en": "Operations", "type": "DEPARTMENT"})
    Employee.objects.create(organization=w.org, employee_no="E-9", name_en="Writer", org_unit=unit, user=site.writer)
    # the lowest priority number that matches wins: a chain for another category is passed over
    second = md.create_category(w.actor, w.org, {"code": "OTH", "name_en": "Other", "sku_prefix": "OTH"})
    elsewhere = {"category_ids": [str(second.pk)]}
    site.chain({"users": [site.three.pk]}, name_en="Other", priority=1, conditions=elsewhere)
    site.chain({"users": [site.two.pk]}, name_en="Unit", priority=2, conditions={"org_unit_ids": [str(unit.pk)]})
    site.chain(
        {"users": [site.one.pk]}, name_en="Category", priority=3, conditions={"category_ids": [str(w.category.pk)]}
    )
    assert site.submit(site.transfer()).waiting_on == [site.two.pk]  # the writer is in that unit
    Employee.objects.all().delete()
    assert site.submit(site.transfer()).waiting_on == [site.one.pk]


def test_approvals_delegations_and_chains_are_audited(site):
    site.set("workflow.allow_delegation", True)
    site.chain({"users": [site.one.pk]})
    instance = site.submit(site.transfer())
    site.act(site.one, instance, "DELEGATE", delegate_to=site.two.pk)
    site.act(site.two, instance)
    actions = set(AuditLog.objects.filter(action__startswith="workflow.").values_list("action", flat=True))
    assert {
        "workflow.approval_workflow.created",
        "workflow.approval.delegate",
        "workflow.approval.approve",
    } <= actions, actions


@pytest.mark.django_db(transaction=True)
def test_two_first_approvals_at_once_make_one_built_in_chain(site, monkeypatch):
    calls: list[str] = []
    real = ApprovalWorkflow.objects.create

    def slow(**fields: Any) -> Any:
        calls.append("create")
        time.sleep(1)
        return real(**fields)

    monkeypatch.setattr(ApprovalWorkflow.objects, "create", slow)

    def make() -> None:
        try:
            design.ensure_defaults(site.world.org, "transfer")
        finally:
            connections.close_all()

    threads = [threading.Thread(target=make) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert len(calls) == 1
