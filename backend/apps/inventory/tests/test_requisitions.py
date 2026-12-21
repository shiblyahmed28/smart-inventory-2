"""Requisitions and entitlements (9.3): the engine's third document type."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone

from apps.warehouses import services as wh
from apps.workflow import selectors
from apps.workflow.models import ApprovalInstance, Requisition, RequisitionLine
from apps.workflow.services import design, engine, entitlements
from core.accounts.models import Employee
from core.notifications.models import Notification
from core.notifications.services import ensure_default_rules
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant
from core.rbac import selectors as rbac

from .world import build_world

pytestmark = pytest.mark.django_db

URL = "/api/v1/requisitions/"
RULES = "/api/v1/entitlements/"
ASK = ["workflow.requisition.view", "workflow.requisition.create", "masterdata.item.view"]
APPROVE = ["workflow.requisition.view", "workflow.requisition.approve"]


class Office:
    def __init__(self, two_orgs: Any) -> None:
        self.two_orgs = two_orgs
        self.world = build_world(two_orgs.a.user, two_orgs.a.organization)
        w = self.world
        w.receive(100)
        self.unit = create_org_unit(w.actor, w.org, {"code": "ACC", "name_en": "Accounts", "type": "DEPARTMENT"})
        self.far = wh.create_warehouse(w.actor, w.org, {"code": "WH-B", "name_en": "Depot"})
        self.asker = self.person(ASK)
        self.employee = Employee.objects.create(
            organization=w.org, employee_no="E-1", name_en="Rahima", designation="Officer", org_unit=self.unit,
            user=self.asker,
        )  # fmt: skip
        self.approver = self.person(APPROVE)

    def person(self, codes: list[str], warehouse: Any = None, code: str | None = None) -> Any:
        user = self.two_orgs.new_user()
        store = (warehouse or self.world.warehouse).pk
        extra = {"code": code} if code else {}
        grant(user, self.world.org, codes, "WAREHOUSES", default_warehouses=[store], **extra)
        return user

    def call(self, user: Any, method: str, url: str, body: Any = None, key: str | None = None, **headers: str) -> Any:
        client = client_for(user, self.world.org)
        if method != "get":
            headers["Idempotency-Key"] = key or str(uuid.uuid4())
        return getattr(client, method)(url, body, format="json", headers=headers)

    def body(self, qty: str = "5", **more: Any) -> dict[str, Any]:
        w = self.world
        return {"warehouse": str(w.warehouse.pk), "lines": [{"item": str(w.item.pk), "qty": qty}], **more}

    def draft(self, qty: str = "5", **more: Any) -> dict[str, Any]:
        made = self.call(self.asker, "post", URL, self.body(qty, **more))
        assert made.status_code == 201, made.content
        return made.json()

    def act(self, verb: str, made: dict[str, Any], user: Any = None) -> Any:
        url = f"{URL}{made['id']}/{verb}/"
        return self.call(user or self.asker, "post", url, **{"If-Match": f'"{made["version"]}"'})

    def submit(self, qty: str = "5") -> dict[str, Any]:
        answer = self.act("submit", self.draft(qty))
        assert answer.status_code == 200, answer.content
        return answer.json()

    def answer(self, requisition: dict[str, Any], action: str = "APPROVE", user: Any = None, **more: Any) -> Any:
        instance = ApprovalInstance.objects.filter(document_id=requisition["id"]).order_by("-id")[0]
        return engine.act(user or self.approver, self.world.org, instance.pk, action, **more)

    def rule(self, **fields: Any) -> Any:
        data = {
            "who_type": "EMPLOYEE", "employee": self.employee.pk, "item": self.world.item.pk, "qty": Decimal(10),
            "period": "MONTH", "mode": "BLOCK", **fields,
        }  # fmt: skip
        return entitlements.create_rule(self.world.actor, self.world.org, data)

    def get(self, made: dict[str, Any], user: Any = None) -> Any:
        return self.call(user or self.asker, "get", f"{URL}{made['id']}/")


@pytest.fixture
def office(two_orgs) -> Office:
    return Office(two_orgs)


def test_a_requisition_is_written_submitted_and_approved(office, django_capture_on_commit_callbacks):
    ensure_default_rules(office.world.org)
    made = office.draft(purpose="Month end")
    assert made["number"].startswith("REQ-") and made["state"] == "DRAFT" and made["org_unit_name_en"] == "Accounts"
    (line,) = made["lines"]
    assert line["base_qty"] == "5.000000" and Decimal(line["available"]) == 100
    with django_capture_on_commit_callbacks(execute=True):
        sent = office.act("submit", made).json()
    assert sent["state"] == "PENDING_APPROVAL"
    with django_capture_on_commit_callbacks(execute=True):
        office.answer(sent)
    done = office.get(made).json()
    assert done["state"] == "APPROVED" and done["lines"][0]["approved_base_qty"] == "5.000000"
    assert Notification.objects.filter(user=office.asker, event_type="requisition.approved").exists()
    assert not Notification.objects.filter(user=office.asker, event_type="approval.completed").exists()
    assert Notification.objects.filter(user=office.approver, event_type="approval.requested").exists()


def test_return_goes_back_to_draft_and_reject_ends_it(office):
    sent = office.submit()
    office.answer(sent, "RETURN", comment="Say why you need them")
    back = office.get(sent).json()
    assert back["state"] == "DRAFT" and back["decision_comment"] == "Say why you need them"
    again = office.act("submit", back).json()
    office.answer(again, "REJECT", comment="No")
    assert office.get(sent).json()["state"] == "REJECTED"
    assert office.act("cancel", office.get(sent).json()).status_code == 409


def test_cancel_takes_the_waiting_approval_back(office):
    sent = office.submit()
    cancelled = office.act("cancel", sent)
    assert cancelled.status_code == 200 and cancelled.json()["state"] == "CANCELLED"
    assert ApprovalInstance.objects.get(document_id=sent["id"]).status == "CANCELLED"


def test_a_stale_version_is_412_and_only_drafts_change(office):
    made = office.draft()
    url = f"{URL}{made['id']}/"
    lines = {"lines": office.body("7")["lines"]}
    stale = {"If-Match": '"0"'}
    assert office.call(office.asker, "patch", url, lines, **stale).status_code == 412
    assert office.call(office.asker, "post", f"{url}submit/", **stale).status_code == 412
    changed = office.call(office.asker, "patch", url, lines, **{"If-Match": f'"{made["version"]}"'})
    assert changed.status_code == 200 and changed.json()["lines"][0]["base_qty"] == "7.000000"
    sent = office.act("submit", changed.json()).json()
    again = office.call(office.asker, "patch", url, lines, **{"If-Match": f'"{sent["version"]}"'})
    assert again.status_code == 409


def test_who_sees_and_who_may_touch_a_requisition(office):
    made = office.draft()
    colleague = office.person(ASK)
    keeper = office.person([*APPROVE, "workflow.requisition.issue"])
    elsewhere = office.person([*APPROVE, "workflow.requisition.issue", "workflow.requisition.view_all"], office.far)
    for user in (colleague, keeper, elsewhere):  # a draft is only its writer's
        assert office.get(made, user).status_code == 404
    sent = office.act("submit", made).json()
    assert office.get(sent, colleague).status_code == 404
    assert office.get(sent, elsewhere).status_code == 404
    assert office.get(sent, keeper).status_code == 200
    assert office.get(sent, office.approver).status_code == 200  # waiting for them
    assert office.act("cancel", sent, colleague).status_code == 404
    assert office.act("cancel", sent, keeper).status_code == 403
    assert office.call(colleague, "get", URL).json()["results"] == []
    assert len(office.call(office.asker, "get", f"{URL}?mine=true").json()["results"]) == 1
    assert office.call(office.person(["masterdata.item.view"]), "get", URL).status_code == 403
    assert office.call(keeper, "post", URL, office.body()).status_code == 403
    stranger = office.two_orgs.new_user()
    grant(stranger, office.two_orgs.b.organization, [*ASK, "workflow.requisition.view_all"])
    other = client_for(stranger, office.two_orgs.b.organization)
    assert other.get(f"{URL}{made['id']}/").status_code == 404
    assert other.get(URL).json()["results"] == []


def test_invalid_input(office):
    w = office.world
    for bad, code in (
        (office.body("0"), 400),
        (office.body(lines=[]), 400),
        ({"lines": office.body()["lines"]}, 400),
        (office.body(warehouse=str(uuid.uuid4())), 404),
        (office.body(org_unit=str(uuid.uuid4())), 404),
        (office.body(lines=[{"item": str(uuid.uuid4()), "qty": "1"}]), 404),
        (office.body(priority="SOON"), 400),
    ):
        assert office.call(office.asker, "post", URL, bad).status_code == code, bad
    assert client_for(office.asker, w.org).post(URL, office.body(), format="json").status_code == 400  # no key
    assert not Requisition.objects.exists()
    key = str(uuid.uuid4())
    first = office.call(office.asker, "post", URL, office.body(), key=key)
    again = office.call(office.asker, "post", URL, office.body(), key=key)
    assert again.json() == first.json() and Requisition.objects.count() == 1
    assert office.call(office.asker, "post", URL, office.body("9"), key=key).status_code == 409


def test_a_block_rule_stops_the_submit_and_counts_what_was_issued(office):
    office.rule()
    made = office.draft("11")
    refused = office.act("submit", made)
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "entitlement_exceeded"
    assert refused.json()["error"]["details"][0]["field"] == "lines[0]"
    assert office.get(made).json()["state"] == "DRAFT" and not ApprovalInstance.objects.exists()

    first = office.submit("6")
    assert first["lines"][0]["entitlement"][0]["over"] is False
    RequisitionLine.objects.filter(requisition_id=first["id"]).update(
        issued_base_qty=Decimal(6), returned_base_qty=Decimal(1), last_issued_at=timezone.now()
    )  # what 9.4's issue will write
    assert office.act("submit", office.draft("6")).status_code == 422  # 5 drawn + 6 > 10
    ok = office.submit("5")
    assert ok["lines"][0]["entitlement"][0]["used"] == "5.000000"


def test_warn_only_says_and_extra_approval_adds_a_step(office):
    boss = office.person(APPROVE, code="ADMIN_OFFICER")
    role = rbac.roles(office.world.org).get(code="ADMIN_OFFICER")
    office.rule(mode="WARN", qty=Decimal(1))
    office.rule(mode="EXTRA_APPROVAL", qty=Decimal(3), extra_role=role.pk)
    sent = office.submit("5")
    assert sorted(x["mode"] for x in sent["lines"][0]["entitlement"] if x["over"]) == ["EXTRA_APPROVAL", "WARN"]
    instance = ApprovalInstance.objects.get(document_id=sent["id"])
    assert len(instance.steps) == 2 and instance.steps[1]["approvers"] == [str(boss.pk)]
    office.answer(sent)
    assert office.get(sent).json()["state"] == "PENDING_APPROVAL"
    office.answer(sent, user=boss)
    assert office.get(sent).json()["state"] == "APPROVED"
    within = office.submit("2")
    assert len(ApprovalInstance.objects.get(document_id=within["id"]).steps) == 1


def test_an_approver_of_the_unit_may_act_without_the_store(office):
    head = office.two_orgs.new_user()
    grant(head, office.world.org, APPROVE, "ORG_UNIT", default_org_unit=office.unit.pk)
    sent = office.submit()
    assert head.pk in ApprovalInstance.objects.get(document_id=sent["id"]).waiting_on
    assert list(selectors.inbox(head, office.world.org))
    office.answer(sent, user=head)
    assert office.get(sent, head).json()["state"] == "APPROVED"


def test_rules_reach_by_role_designation_and_unit(office):
    role_holder = rbac.assignments(office.world.org).filter(user=office.asker)[0]
    for fields in (
        {"who_type": "ROLE", "role": role_holder.role_id},
        {"who_type": "DESIGNATION", "designation": " officer "},
        {"who_type": "ORG_UNIT", "org_unit": office.unit.pk},
    ):
        rule = office.rule(employee=None, **fields)
        assert office.act("submit", office.draft("11")).status_code == 422, fields
        entitlements.set_active(office.world.actor, office.world.org, rule.pk, False)
    office.rule(item=None, category=office.world.category.pk)
    assert office.act("submit", office.draft("11")).status_code == 422
    office.rule(who_type="DESIGNATION", employee=None, designation="Driver", qty=Decimal(0))
    assert office.act("submit", office.draft("5")).status_code == 200


@pytest.mark.parametrize(
    ("period", "start"),
    [("DAY", date(2026, 12, 20)), ("MONTH", date(2026, 12, 1)), ("QUARTER", date(2026, 10, 1)),
     ("YEAR", date(2026, 7, 1))],
)  # fmt: skip
def test_periods_follow_the_fiscal_year(office, period, start):
    assert entitlements.period_start(office.world.org, period, date(2026, 12, 20)) == start


def test_the_entitlement_endpoints(office):
    admin = office.two_orgs.new_user()
    grant(admin, office.world.org, ["workflow.entitlement.manage"])
    body = {"who_type": "EMPLOYEE", "employee": str(office.employee.pk), "item": str(office.world.item.pk),
            "qty": "10", "period": "MONTH", "mode": "WARN"}  # fmt: skip
    made = office.call(admin, "post", RULES, body)
    assert made.status_code == 201, made.content
    url = f"{RULES}{made.json()['id']}/"
    assert office.call(admin, "get", RULES).json()["count"] == 1
    assert office.call(admin, "patch", url, {"qty": "4"}).json()["qty"] == "4.000000"
    assert office.call(admin, "delete", url).json()["is_active"] is False
    assert office.call(admin, "post", f"{url}reactivate/").json()["is_active"] is True
    for user in (office.asker, office.person(["workflow.entitlement.manage"])):
        assert office.call(user, "get", RULES).status_code == 403
        assert office.call(user, "post", RULES, body).status_code == 403
    for bad in (
        {**body, "employee": None},
        {**body, "category": str(office.world.category.pk)},
        {**body, "qty": "-1"},
        {**body, "mode": "EXTRA_APPROVAL"},
    ):
        assert office.call(admin, "post", RULES, bad).status_code == 400, bad
    assert office.call(admin, "post", RULES, {**body, "item": str(uuid.uuid4())}).status_code == 404
    stranger = office.two_orgs.new_user()
    grant(stranger, office.two_orgs.b.organization, ["workflow.entitlement.manage"])
    assert client_for(stranger, office.two_orgs.b.organization).get(url).status_code == 404


def test_the_requester_may_attach_and_the_store_may_read(office):
    made = office.draft()
    record = selectors.requisition_owner(office.world.org, uuid.UUID(made["id"]))
    assert record is not None and office.asker.pk in record.own_user_ids
    assert record.warehouse_id == office.world.warehouse.pk


# ---------------------------------------------------------------- added by the phase 9 audit
def test_the_store_is_told_of_a_submission_and_the_requester_of_a_rejection(office, django_capture_on_commit_callbacks):
    ensure_default_rules(office.world.org)
    incharge = office.person(["workflow.requisition.view"], code="STORE_INCHARGE")
    with django_capture_on_commit_callbacks(execute=True):
        sent = office.submit("3")
    assert Notification.objects.filter(user=incharge, event_type="requisition.submitted").count() >= 1
    with django_capture_on_commit_callbacks(execute=True):
        office.answer(sent, "REJECT", comment="Not this month")
    assert Notification.objects.filter(user=office.asker, event_type="requisition.rejected").exists()


def test_a_units_chain_follows_the_unit_the_request_is_for(office):
    w = office.world
    other = create_org_unit(w.actor, w.org, {"code": "OPS", "name_en": "Operations", "type": "DEPARTMENT"})
    boss = office.person(APPROVE)
    # one who may request for that unit too
    grant(office.asker, w.org, ["workflow.requisition.create"], "ORG_UNIT", default_org_unit=other.pk)
    data = {
        "document_type": "requisition", "name_en": "Operations", "priority": 1,
        "conditions": {"org_unit_ids": [str(other.pk)]}, "steps": [{"users": [str(boss.pk)]}],
    }  # fmt: skip
    design.create_workflow(w.actor, w.org, data)
    made = office.draft("1", org_unit=str(other.pk))
    assert office.act("submit", made).status_code == 200
    assert ApprovalInstance.objects.get(document_id=made["id"]).waiting_on == [boss.pk]
