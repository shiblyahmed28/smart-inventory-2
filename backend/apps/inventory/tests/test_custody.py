"""Custody of returnable items (9.6): the register follows the ledger."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.db import connections, transaction
from django.utils import timezone

from apps.inventory import selectors as inventory
from apps.inventory.models import InventoryTransaction, InventoryUnit
from apps.inventory.services import units
from apps.inventory.services.posting import reverse_transaction
from apps.masterdata import services as md
from apps.masterdata.models import Item, ItemType
from apps.warehouses import services as wh
from apps.workflow.models import ApprovalInstance, CustodyRecord, CustodyWriteOff
from apps.workflow.services import custody, engine
from core.accounts.models import Employee
from core.common.exceptions import InvalidState, UnprocessableError
from core.notifications.models import Notification
from core.notifications.services import ensure_default_rules
from core.organizations.tests.fixtures import client_for, grant
from tests.concurrency.test_posting_concurrency import run_together

from .world import build_world

pytestmark = pytest.mark.django_db

URL = "/api/v1/custody/"
MANAGE = ["workflow.custody.manage"]


class Loans:
    def __init__(self, two_orgs: Any) -> None:
        self.two_orgs = two_orgs
        w = self.world = build_world(two_orgs.a.user, two_orgs.a.organization)
        Item.objects.filter(pk=w.item.pk).update(is_returnable=True)
        w.receive(20)
        self.far = wh.create_warehouse(w.actor, w.org, {"code": "WH-B", "name_en": "Depot"})
        self.borrower = two_orgs.new_user()
        grant(self.borrower, w.org, ["masterdata.item.view"])
        self.employee = self.person("E-1", "Karim", self.borrower)
        self.second = self.person("E-2", "Latif")
        self.party = md.party_for(self.employee, organization=w.org, actor=w.actor)
        self.keeper = self.user(MANAGE)
        self.approver = self.user(["inventory.adjustment.post"])

    def person(self, number: str, name: str, user: Any = None) -> Employee:
        return Employee.objects.create(organization=self.world.org, employee_no=number, name_en=name, user=user)

    def user(self, codes: list[str], warehouse: Any = None, scope: str = "WAREHOUSES") -> Any:
        user = self.two_orgs.new_user()
        store = (warehouse or self.world.warehouse).pk
        more = {"default_warehouses": [store]} if scope == "WAREHOUSES" else {}
        grant(user, self.world.org, codes, scope, **more)
        return user

    def lend(self, qty: int = 5, **more: Any) -> Any:
        return self.world.issue(qty, counterparty_id=self.party.pk, **more).transaction

    def back(self, qty: int) -> Any:
        w = self.world
        line = w.line(qty, target=w.a, to_status="RETURNED")
        return w.post("RETURN", line, counterparty_id=self.party.pk).transaction

    def record(self) -> CustodyRecord:
        return CustodyRecord.objects.order_by("id")[0]

    def call(self, user: Any, method: str, url: str, body: Any = None, key: str | None = None) -> Any:
        headers = {} if method == "get" else {"Idempotency-Key": key or str(uuid.uuid4())}
        return getattr(client_for(user, self.world.org), method)(url, body, format="json", headers=headers)

    def answer(self, action: str = "APPROVE", **more: Any) -> Any:
        instance = ApprovalInstance.objects.filter(document_type="custody_writeoff").order_by("-id")[0]
        return engine.act(self.approver, self.world.org, instance.pk, action, **more)


@pytest.fixture
def loans(two_orgs) -> Loans:
    return Loans(two_orgs)


def test_issuing_opens_custody_and_returning_closes_it_in_parts(loans):
    txn = loans.lend(5)
    record = loans.record()
    assert (record.outstanding, record.state, record.party_id) == (5, "OPEN", loans.party.pk)
    assert record.due_date == timezone.localdate(txn.posted_at) + timedelta(days=30)
    loans.back(2)
    assert loans.record().outstanding == 3 and loans.record().state == "OPEN"
    loans.back(3)
    assert loans.record().state == "RETURNED" and loans.record().closed_at


def test_what_is_not_returnable_opens_nothing_and_the_item_type_sets_the_date(loans):
    w = loans.world
    w.receive(3, item=w.other)
    w.issue(1, item=w.other, counterparty_id=loans.party.pk)
    assert not CustodyRecord.objects.exists()
    ItemType.objects.filter(pk=w.item.item_type_id).update(custody_days=7)
    txn = loans.lend(1)
    assert loans.record().due_date == timezone.localdate(txn.posted_at) + timedelta(days=7)


def test_a_failed_issue_and_a_replay_leave_one_truth(loans):
    with pytest.raises(UnprocessableError):
        loans.lend(50)
    assert not CustodyRecord.objects.exists()
    key = str(uuid.uuid4())
    loans.lend(4, key=key)
    loans.lend(4, key=key)
    assert CustodyRecord.objects.count() == 1 and loans.world.on_hand() == 16


def test_reversals_undo_the_register(loans):
    w = loans.world
    lent = loans.lend(5)
    returned = loans.back(2)
    with pytest.raises(InvalidState):  # part of it is back: undo that first
        reverse_transaction(InventoryTransaction.objects.get(pk=lent.pk), w.actor, "mistake")
    reverse_transaction(InventoryTransaction.objects.get(pk=returned.pk), w.actor, "mistake")
    assert loans.record().outstanding == 5 and loans.record().state == "OPEN"
    reverse_transaction(InventoryTransaction.objects.get(pk=lent.pk), w.actor, "mistake")
    assert loans.record().state == "CANCELLED" and w.on_hand() == 20
    assert inventory.ledger_mismatches() == []


@pytest.mark.django_db(transaction=True)
def test_two_issues_for_the_last_stock_open_one_record(two_orgs):
    loans = Loans(two_orgs)
    results = run_together(lambda: str(loans.lend(15).pk), lambda: str(loans.lend(15).pk))
    assert sorted(outcome for outcome, _ in results) == ["ok", "refused"], results
    assert CustodyRecord.objects.count() == 1 and loans.world.on_hand() == 5


def test_the_register_and_handing_on(loans):
    loans.lend(5)
    pk = loans.record().pk
    (row,) = loans.call(loans.keeper, "get", URL).json()["results"]
    assert (row["outstanding"], row["holder_name_en"], row["overdue"]) == ("5.000000", "Karim", False)
    assert loans.call(loans.keeper, "get", f"{URL}{pk}/").status_code == 200
    assert loans.call(loans.keeper, "get", f"{URL}?overdue=true").json()["results"] == []
    body = {"employee": str(loans.second.pk), "qty": "2"}
    key = str(uuid.uuid4())
    done = loans.call(loans.keeper, "post", f"{URL}{pk}/transfer/", body, key=key)
    assert done.status_code == 201, done.content
    assert done.json()["holder_name_en"] == "Latif" and loans.record().outstanding == 3
    assert loans.call(loans.keeper, "post", f"{URL}{pk}/transfer/", body, key=key).json() == done.json()
    for bad in ({}, {**body, "qty": "4"}, {**body, "qty": "0"}, {"employee": str(loans.employee.pk)}):
        assert loans.call(loans.keeper, "post", f"{URL}{pk}/transfer/", bad).status_code == 400, bad
    unknown = {"employee": str(uuid.uuid4())}
    assert loans.call(loans.keeper, "post", f"{URL}{pk}/transfer/", unknown).status_code == 404
    mine = loans.call(loans.borrower, "get", f"{URL}mine/").json()["results"]
    assert [x["outstanding"] for x in mine] == ["3.000000"]
    with pytest.raises(InvalidState):  # handed on: the issue cannot simply be undone
        reverse_transaction(InventoryTransaction.objects.get(pk=loans.record().issued_txn_id), loans.world.actor, "x")


def test_who_may_and_who_may_not(loans):
    loans.lend(5)
    pk = loans.record().pk
    nobody = loans.user(["masterdata.item.view"])
    elsewhere = loans.user(MANAGE, loans.far)
    stranger = loans.two_orgs.b.client
    for method, url, body in (
        ("get", URL, None), ("get", f"{URL}{pk}/", None), ("post", f"{URL}{pk}/transfer/", {}),
        ("post", f"{URL}{pk}/write-off/", {"reason": "x"}), ("get", f"{URL}clearance/", None),
    ):  # fmt: skip
        assert loans.call(nobody, method, url, body).status_code == 403, url
    assert loans.call(elsewhere, "get", URL).json()["results"] == []
    assert loans.call(elsewhere, "get", f"{URL}{pk}/").status_code == 404
    assert loans.call(elsewhere, "post", f"{URL}{pk}/write-off/", {"reason": "x"}).status_code == 404
    assert loans.call(elsewhere, "get", f"{URL}clearance/?employee={loans.employee.pk}").status_code == 403
    headers = {"Idempotency-Key": str(uuid.uuid4())}
    assert stranger.get(f"{URL}{pk}/").status_code == 404
    assert stranger.post(f"{URL}{pk}/write-off/", {"reason": "x"}, format="json", headers=headers).status_code == 404
    assert stranger.get(f"{URL}clearance/?employee={loans.employee.pk}").status_code == 404
    assert stranger.get(f"{URL}mine/").json()["results"] == []


def test_clearance_lists_what_an_employee_still_holds(loans):
    admin = loans.user(["workflow.custody.clearance"], scope="ORGANIZATION")
    url = f"{URL}clearance/?employee={loans.employee.pk}"
    assert loans.call(admin, "get", url).json() == {"employee": str(loans.employee.pk), "clear": True, "items": []}
    loans.lend(3)
    found = loans.call(admin, "get", url).json()
    assert found["clear"] is False and [x["outstanding"] for x in found["items"]] == ["3.000000"]
    assert loans.call(admin, "get", f"{URL}clearance/").status_code == 400
    assert loans.call(admin, "get", f"{URL}clearance/?employee={uuid.uuid4()}").status_code == 404


def test_a_write_off_waits_for_approval_and_posts_the_loss(loans):
    w = loans.world
    loans.lend(5)
    pk = loans.record().pk
    url = f"{URL}{pk}/write-off/"
    for bad in ({}, {"reason": " "}, {"reason": "lost", "qty": "6"}):
        assert loans.call(loans.keeper, "post", url, bad).status_code == 400, bad
    asked = loans.call(loans.keeper, "post", url, {"reason": "Lost in the field", "qty": "2"})
    assert asked.status_code == 201, asked.content
    assert asked.json()["state"] == "PENDING" and loans.record().written_off_qty == 0
    assert loans.call(loans.keeper, "post", url, {"reason": "again", "qty": "4"}).status_code == 400  # 3 are free
    (row,) = loans.call(loans.keeper, "get", f"{URL}?search={asked.json()['number']}").json()["results"]
    assert row["waiting_write_offs"][0]["reason"] == "Lost in the field"
    loans.answer()
    record = loans.record()
    assert (record.written_off_qty, record.outstanding) == (2, 3)
    lost = InventoryTransaction.objects.get(txn_type="ADJUSTMENT")
    assert lost.reason_code == "LOST" and w.on_hand() == 15 and w.on_hand(status="QUARANTINED") == 0
    assert inventory.ledger_mismatches() == []
    with pytest.raises(InvalidState):
        reverse_transaction(lost, w.actor, "found it")

    asked = loans.call(loans.keeper, "post", url, {"reason": "Lost too"})
    loans.answer("REJECT", comment="Find it")
    assert CustodyWriteOff.objects.get(pk=asked.json()["id"]).state == "REJECTED"
    assert loans.record().outstanding == 3


def test_overdue_tells_holder_and_store_once_a_week(loans, django_capture_on_commit_callbacks):
    ensure_default_rules(loans.world.org)
    loans.lend(1)
    later = timezone.now() + timedelta(days=40)
    with django_capture_on_commit_callbacks(execute=True):
        assert custody.notify_overdue(now=later) == 1
    assert custody.notify_overdue(now=later) == 0
    assert custody.notify_overdue(now=later + timedelta(days=8)) == 1
    assert Notification.objects.filter(user=loans.borrower, event_type="custody.overdue").exists()


def test_the_reports(loans):
    loans.lend(4)
    CustodyRecord.objects.update(due_date=timezone.localdate() - timedelta(days=3))
    reader = loans.two_orgs.new_user()
    grant(reader, loans.world.org, ["analytics.report.view", *MANAGE], code="ORG_ADMIN")
    client = client_for(reader, loans.world.org)
    for code in ("custody_outstanding", "custody_overdue"):
        found = client.post(f"/api/v1/reports/{code}/data/", {}, format="json")
        assert found.status_code == 200, found.content
        (row,) = found.json()["results"]
        assert (row["outstanding"], row["days_over"]) == (Decimal("4").to_eng_string(), 3), row


# ---------------------------------------------------------------- serialized units (audit of phase 9)
def a_unit(loans: Loans, name: str, **extra: Any) -> Any:
    w = loans.world
    item = w.new_item(name, tracking_mode="SERIALIZED", **extra)
    Item.objects.filter(pk=item.pk).update(is_returnable=True)
    txn = w.receive(1, item=item).transaction
    unit_id = txn.lines.get().unit_id
    assert unit_id is not None
    return InventoryUnit.objects.get(pk=unit_id)


def lend_unit(loans: Loans, unit: Any) -> Any:
    w = loans.world
    line = w.line(1, item=unit.item, source=w.a, unit_id=unit.pk)
    return w.post("ISSUE", line, counterparty_id=loans.party.pk).transaction


def test_a_unit_opens_custody_and_handing_over_moves_the_custodian(loans):
    unit = a_unit(loans, "Radio")
    lend_unit(loans, unit)
    record = loans.record()
    assert (record.unit_id, record.outstanding) == (unit.pk, 1)
    url = f"{URL}{record.pk}/transfer/"
    assert loans.call(loans.keeper, "post", url, {"employee": str(loans.second.pk)}).status_code == 201
    unit.refresh_from_db()
    assert unit.custodian_party.employee_id == loans.second.pk


def test_writing_off_a_container_closes_what_was_inside(loans):
    box, inside = a_unit(loans, "Case"), a_unit(loans, "Meter")
    units.attach(loans.world.actor, inside, box.pk)
    lend_unit(loans, box)  # what is inside goes with it
    assert CustodyRecord.objects.filter(state="OPEN").count() == 2
    record = CustodyRecord.objects.get(unit_id=box.pk)
    assert loans.call(loans.keeper, "post", f"{URL}{record.pk}/write-off/", {"reason": "lost"}).status_code == 201
    loans.answer()
    assert set(CustodyRecord.objects.values_list("state", flat=True)) == {"WRITTEN_OFF"}
    assert inventory.ledger_mismatches() == []


@pytest.mark.django_db(transaction=True)
def test_approving_a_write_off_takes_locks_in_the_posting_order(two_orgs):
    """Posting locks the unit, then the custody record. An approval holding the record while it waits for the unit would
    deadlock with a return of the same unit."""
    loans = Loans(two_orgs)
    unit = a_unit(loans, "Radio")
    lend_unit(loans, unit)
    record = loans.record()
    custody.ask_write_off(loans.keeper, loans.world.org, record.pk, "lost")
    failed: list[BaseException] = []

    def approve() -> None:
        try:
            loans.answer()
        except BaseException as error:  # reported by the main thread
            failed.append(error)
        finally:
            connections.close_all()

    thread = threading.Thread(target=approve)
    with transaction.atomic():
        InventoryUnit.objects.select_for_update().get(pk=unit.pk)  # a posting of this unit, part way
        thread.start()
        time.sleep(2)
        CustodyRecord.objects.select_for_update(nowait=True).get(pk=record.pk)
    thread.join(timeout=30)
    assert not failed and loans.record().state == "WRITTEN_OFF", failed
