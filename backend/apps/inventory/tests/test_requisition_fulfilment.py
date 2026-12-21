"""Reserve on approval, issue, collect, expire (9.4)."""

from __future__ import annotations

import re
import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connections, transaction
from django.utils import timezone

from apps.inventory import selectors as inventory
from apps.inventory.models import InventoryBalance, InventoryTransaction
from apps.inventory.services.posting import reverse_transaction
from apps.masterdata.models import UOM
from apps.warehouses import services as wh
from apps.workflow.models import Requisition, RequisitionIssue, RequisitionLine
from apps.workflow.services import fulfilment
from core.audit.models import AuditLog
from core.notifications.models import Notification
from core.notifications.services import ensure_default_rules
from core.organizations.tests.fixtures import client_for, grant
from core.rbac.models import RoleAssignment
from core.rbac.selectors import bump_rbac_version
from core.settings_registry import services as settings_services
from tests.concurrency.test_posting_concurrency import run_together

from .test_requisitions import APPROVE, URL, Office

pytestmark = pytest.mark.django_db

SLOTS = "/api/v1/collection-slots/"
STORE = ["workflow.requisition.view", "workflow.requisition.issue", "files.attachment.view"]


class Store(Office):
    def __init__(self, two_orgs: Any) -> None:
        super().__init__(two_orgs)
        self.keeper = self.person(STORE)

    def approved(self, qty: str = "10") -> dict[str, Any]:
        sent = self.submit(qty)
        self.answer(sent)
        return self.get(sent).json()

    def post(self, made: dict[str, Any], verb: str, body: Any = None, user: Any = None, key: str | None = None) -> Any:
        return self.call(user or self.keeper, "post", f"{URL}{made['id']}/{verb}/", body or {}, key=key)

    def reserved(self) -> Decimal:
        rows = inventory.reservations(self.world.org, None, {"state": "ACTIVE"})
        return sum((x.qty - x.used for x in rows), Decimal(0))

    def set(self, key: str, value: Any) -> None:
        settings_services.set_value(self.two_orgs.a.user, key, value, organization=self.world.org)

    def pick(self, made: dict[str, Any], qty: str) -> dict[str, Any]:
        return {"line": made["lines"][0]["id"], "location": str(self.world.a.pk), "qty": qty}


@pytest.fixture
def store(two_orgs) -> Store:
    return Store(two_orgs)


def test_approval_holds_issue_consumes_and_never_more_than_approved(store):
    made = store.approved("10")
    assert made["state"] == "APPROVED" and store.reserved() == 10 and made["expires_at"]
    seen = client_for(store.keeper, store.world.org).get(f"{URL}{made['id']}/").json()
    assert seen["holds"][0]["qty"] == "10.000000"
    key = str(uuid.uuid4())
    body = {"picks": [store.pick(made, "4")]}
    first = store.post(made, "issue", body, key=key)
    assert first.status_code == 200, first.content
    assert first.json()["state"] == "PARTIALLY_ISSUED" and store.reserved() == 6
    assert store.world.on_hand() == 96
    again = store.post(made, "issue", body, key=key)
    assert again.json() == first.json() and store.world.on_hand() == 96
    assert store.post(made, "issue", {"picks": [store.pick(made, "5")]}, key=key).status_code == 409
    over = store.post(made, "issue", {"picks": [store.pick(made, "7")]})
    assert over.status_code == 422 and over.json()["error"]["code"] == "over_issued"
    assert store.world.on_hand() == 96 and store.reserved() == 6
    done = store.post(made, "issue").json()  # no picks: what is held
    assert done["state"] == "COMPLETED" and store.reserved() == 0 and store.world.on_hand() == 90
    assert done["lines"][0]["issued_base_qty"] == "10.000000" and len(done["issues"]) == 2
    assert store.post(made, "issue").status_code == 409


def test_reversing_an_issue_owes_and_holds_the_goods_again(store):
    made = store.approved("10")
    store.post(made, "issue")
    txn = RequisitionIssue.objects.get().transaction_id
    reverse_transaction(InventoryTransaction.objects.get(pk=txn), store.world.actor, "wrong person")
    back = store.get(made).json()
    assert back["state"] == "APPROVED" and back["lines"][0]["issued_base_qty"] == "0.000000"
    assert back["issues"][0]["reversed_at"] and store.reserved() == 10 and store.world.on_hand() == 100


def test_not_enough_stock_writes_nothing(store):
    made = store.approved("10")
    bad = store.pick(made, "10") | {"location": str(store.world.b.pk)}  # nothing lies there
    refused = store.post(made, "issue", {"picks": [bad]})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "insufficient_stock"
    assert store.world.on_hand() == 100 and store.reserved() == 10 and not RequisitionIssue.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_two_store_keepers_cannot_issue_more_than_approved(two_orgs):
    store = Store(two_orgs)
    made = store.approved("10")
    pk, org = uuid.UUID(made["id"]), store.world.org
    picks = [fulfilment.Pick(uuid.UUID(made["lines"][0]["id"]), store.world.a.pk, Decimal(10))]
    other = store.person(STORE)
    results = run_together(
        *[lambda u=u: str(fulfilment.issue(u, org, pk, picks, str(uuid.uuid4())).pk) for u in (store.keeper, other)]
    )
    assert sorted(outcome for outcome, _ in results) == ["ok", "refused"], results
    assert store.world.on_hand() == 90 and Requisition.objects.get(pk=pk).state == "COMPLETED"


def test_cancel_releases(store):
    made = store.approved("10")
    assert store.act("cancel", made).status_code == 200
    assert store.reserved() == 0


def test_expiry_releases_the_rest(store, django_capture_on_commit_callbacks):
    ensure_default_rules(store.world.org)
    made = store.approved("10")
    store.post(made, "issue", {"picks": [store.pick(made, "4")]})
    assert fulfilment.expire_due() == 0
    with django_capture_on_commit_callbacks(execute=True):
        assert fulfilment.expire_due(timezone.now() + timedelta(days=8)) == 1
    assert store.get(made).json()["state"] == "EXPIRED" and store.reserved() == 0
    assert Notification.objects.filter(user=store.asker, event_type="requisition.expired").exists()


def test_shortage_waits_or_approves_partly(store):
    made = store.approved("150")
    assert store.reserved() == 100 and made["lines"][0]["approved_base_qty"] == "150.000000"
    issued = store.post(made, "issue").json()
    assert issued["state"] == "PARTIALLY_ISSUED" and store.reserved() == 0
    assert store.post(made, "issue").status_code == 422
    store.world.receive(80)
    assert fulfilment.hold_waiting() == 1 and store.reserved() == 50
    assert store.post(made, "issue").json()["state"] == "COMPLETED"

    store.set("workflow.reservation_shortage", "PARTIAL")
    partly = store.approved("40")  # 30 are left
    assert partly["lines"][0]["approved_base_qty"] == "30.000000" and store.reserved() == 30
    assert store.post(partly, "issue").json()["state"] == "COMPLETED"
    nothing = store.approved("5")  # none at all: approved in full, it waits
    assert nothing["lines"][0]["approved_base_qty"] == "5.000000" and nothing["state"] == "APPROVED"


def test_the_handover_code_reaches_only_the_requester(store, django_capture_on_commit_callbacks):
    ensure_default_rules(store.world.org)
    made = store.approved("10")
    assert store.post(made, "handover-code").status_code == 409  # nothing issued yet
    store.post(made, "issue")
    with django_capture_on_commit_callbacks(execute=True):
        sent = store.post(made, "handover-code")
    assert sent.status_code == 200 and set(sent.json()) == {"sent", "expires_at"}
    (note,) = Notification.objects.filter(event_type="requisition.handover_code")
    assert note.user_id == store.asker.pk
    code = re.search(r"\b\d{6}\b", note.body).group()  # type: ignore[union-attr]
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    refused = store.post(made, "handover", {"code": wrong})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "wrong_code"
    assert AuditLog.objects.filter(action="workflow.requisition.handover_code_wrong").count() == 1
    assert Requisition.objects.get().code_attempts == 1
    done = store.post(made, "handover", {"code": code})
    assert done.status_code == 200 and done.json()["issues"][0]["method"] == "CODE"
    assert store.post(made, "handover", {"code": code}).status_code == 409


def test_a_code_dies_after_five_wrong_tries_and_the_requester_may_confirm_themselves(store):
    made = store.approved("10")
    store.post(made, "issue")
    store.post(made, "handover-code")
    Requisition.objects.update(code_attempts=5)
    assert store.post(made, "handover", {"code": "000000"}).status_code == 422
    mine = store.post(made, "handover", user=store.asker)
    assert mine.status_code == 200 and mine.json()["issues"][0]["method"] == "REQUESTER"


def test_collection_times(store, django_capture_on_commit_callbacks):
    ensure_default_rules(store.world.org)
    made = store.approved("10")
    start = timezone.now() + timedelta(hours=5)
    body = {"warehouse": str(store.world.warehouse.pk), "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=1)).isoformat()}  # fmt: skip
    slot = store.call(store.keeper, "post", SLOTS, body)
    assert slot.status_code == 201, slot.content
    assert store.call(store.asker, "post", SLOTS, body).status_code == 403
    assert store.call(store.keeper, "post", SLOTS, body | {"ends_at": body["starts_at"]}).status_code == 400
    assert store.call(store.keeper, "post", SLOTS, body | {"warehouse": str(store.far.pk)}).status_code == 404
    assert store.call(store.asker, "get", SLOTS).json()["results"][0]["taken"] == 0
    chosen = store.post(made, "slot", {"slot": slot.json()["id"]}, user=store.asker)
    assert chosen.status_code == 200 and chosen.json()["slot"]["id"] == slot.json()["id"]
    other = store.approved("5")
    full = store.post(other, "slot", {"slot": slot.json()["id"]}, user=store.asker)
    assert full.status_code == 422 and full.json()["error"]["code"] == "slot_full"
    with django_capture_on_commit_callbacks(execute=True):
        assert fulfilment.remind_collections() == 1
    assert fulfilment.remind_collections() == 0
    assert Notification.objects.filter(user=store.asker, event_type="requisition.collection_reminder").exists()
    assert store.call(store.keeper, "delete", f"{SLOTS}{slot.json()['id']}/").status_code == 200
    assert store.get(made).json()["slot"] is None


def test_the_printed_note(store):
    made = store.approved("10")
    client_url = f"{URL}{made['id']}/note/"
    page = store.call(store.asker, "get", f"{client_url}?output=html")
    assert page.status_code == 200 and made["number"] in page.content.decode() and "রিকুইজিশন" in page.content.decode()
    pdf = store.call(store.asker, "get", client_url)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert store.call(store.person(STORE, store.far), "get", client_url).status_code == 404


def test_the_printed_note_writes_a_feet_inches_unit_so(store):
    made = store.approved("10")
    UOM.objects.filter(code="EACH").update(uom_class="LENGTH", decimals_allowed=True, display_format="ft-in")
    page = store.call(store.asker, "get", f"{URL}{made['id']}/note/?output=html")
    assert "10\u2032-0\u2033" in page.content.decode()


def test_who_may_do_the_stores_work(store):
    made = store.approved("10")
    elsewhere = store.person([*STORE, *APPROVE, "workflow.requisition.view_all"], store.far)
    stranger = store.two_orgs.b.user
    slot = {"slot": str(uuid.uuid4())}
    for verb, body in (("issue", {}), ("reserve", {}), ("handover-code", {}), ("handover", {}), ("slot", slot)):
        assert store.post(made, verb, body, user=elsewhere).status_code == 404, verb
        client_url = f"{URL}{made['id']}/{verb}/"
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        other = store.two_orgs.b.client.post(client_url, body, format="json", headers=headers)
        assert other.status_code == 404, (verb, stranger)
    for verb in ("issue", "reserve", "handover-code"):
        assert store.post(made, verb, user=store.asker).status_code == 403, verb
    assert store.post(made, "issue", {"picks": [{"line": "x"}]}).status_code == 400
    assert store.post(made, "issue", {"picks": [store.pick(made, "-1")]}).status_code == 400
    assert store.post(made, "slot", {}, user=store.asker).status_code == 400
    assert store.post(made, "handover", {"attachment": "x"}).status_code == 400
    assert store.post(made, "reserve").status_code == 200 and store.reserved() == 10


def test_the_reports(store):
    made = store.approved("10")
    store.rule(mode="WARN", qty=Decimal(20))
    store.post(made, "issue", {"picks": [store.pick(made, "4")]})
    reader = store.two_orgs.new_user()
    codes = ["analytics.report.view", "workflow.requisition.view", "workflow.entitlement.manage"]
    grant(reader, store.world.org, codes, code="ORG_ADMIN")
    client = client_for(reader, store.world.org)
    owed = client.post("/api/v1/reports/requisitions_outstanding/data/", {}, format="json")
    assert owed.status_code == 200, owed.content
    (row,) = owed.json()["results"]
    assert (row["asked"], row["issued"], row["outstanding"]) == ("10", "4", "6")
    assert client.post("/api/v1/reports/requisitions_issued/data/", {}, format="json").json()["results"]
    used = client.post("/api/v1/reports/entitlement_usage/data/", {}, format="json").json()["results"]
    assert (used[0]["used"], used[0]["remaining"]) == ("4", "16")


def test_an_approver_may_approve_less_than_asked(store):
    sent = store.submit("10")
    line = sent["lines"][0]["id"]
    assert store.get(sent, store.approver).json()["may_adjust"] is True and sent["may_adjust"] is False
    lower = {"lines": [{"line": line, "qty": "4"}]}
    assert store.post(sent, "quantities", lower, user=store.asker).status_code == 403
    elsewhere = store.person(APPROVE, store.far)
    assert store.post(sent, "quantities", lower, user=elsewhere).status_code == 404
    for bad in ("11", "-1", "0"):
        body = {"lines": [{"line": line, "qty": bad}]}
        assert store.post(sent, "quantities", body, user=store.approver).status_code == 400, bad
    assert store.post(sent, "quantities", {"lines": []}, user=store.approver).status_code == 400
    changed = store.post(sent, "quantities", lower, user=store.approver)
    assert changed.status_code == 200 and changed.json()["lines"][0]["approved_base_qty"] == "4.000000"
    store.answer(sent)
    assert store.reserved() == 4
    assert store.post(sent, "quantities", lower, user=store.approver).status_code == 409
    queue = store.call(store.keeper, "get", f"{URL}?queue=true").json()["results"]
    assert [x["number"] for x in queue] == [sent["number"]]
    stores = store.call(store.asker, "get", f"{URL}stores/").json()
    assert {x["code"] for x in stores} == {"WH-B", store.world.warehouse.code}


# ---------------------------------------------------------------- added by the phase 9 audit
def test_entitlement_counts_only_what_left_the_store_in_the_period(store, monkeypatch):
    store.rule()
    made = store.approved("10")
    today = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: today - timedelta(days=45))
    assert store.post(made, "issue", {"picks": [store.pick(made, "4")]}).status_code == 200
    monkeypatch.setattr(timezone, "now", lambda: today)
    assert store.post(made, "issue", {"picks": [store.pick(made, "2")]}).status_code == 200
    asked = store.submit("1")
    assert asked["lines"][0]["entitlement"][0]["used"] == "2.000000"  # not the 4 of last month


def test_collection_slots_of_elsewhere_are_not_found(store):
    start = timezone.now() + timedelta(days=1)
    body = {
        "warehouse": str(store.world.warehouse.pk), "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=1)).isoformat(), "capacity": 1,
    }  # fmt: skip
    made = store.call(store.keeper, "post", SLOTS, body)
    assert made.status_code == 201, made.content
    url = f"{SLOTS}{made.json()['id']}/"
    assert store.call(store.person(STORE, store.far), "delete", url).status_code == 404
    stranger = store.two_orgs.b.client
    headers = {"Idempotency-Key": str(uuid.uuid4())}
    assert stranger.delete(url, headers=headers).status_code == 404
    assert stranger.get(SLOTS).json()["results"] == []
    lines = {"lines": [{"line": str(uuid.uuid4()), "qty": "1"}]}
    sent = store.submit("2")
    there = f"{URL}{sent['id']}/quantities/"
    assert stranger.post(there, lines, format="json", headers=headers).status_code == 404


def test_receipt_confirmed_with_a_signed_note(store):
    made = store.approved("10")
    assert store.post(made, "issue").status_code == 200
    assert store.post(made, "handover", {"attachment": str(uuid.uuid4())}).status_code == 404
    signer = store.person([*STORE, "files.attachment.upload", "files.attachment.view"])
    upload = {
        "owner_type": "workflow.requisition", "owner_id": made["id"],
        "file": SimpleUploadedFile("signed.pdf", b"%PDF-1.4\n%%EOF\n"),
    }  # fmt: skip
    attached = client_for(signer, store.world.org).post("/api/v1/attachments/", upload, format="multipart")
    assert attached.status_code == 201, attached.content
    done = store.post(made, "handover", {"attachment": attached.json()["id"]}, user=signer)
    assert done.status_code == 200, done.content
    assert done.json()["issues"][0]["method"] == "ATTACHMENT"


def test_the_dashboard_counts_requisitions_waiting_for_approval(store):
    reader = store.person(["analytics.dashboard.view", "inventory.stock.view", *APPROVE])
    url = "/api/v1/dashboard-widgets/pending_approvals/data/"
    store.submit("2")  # asked once only: widget answers are cached
    answer = store.call(reader, "get", url)
    assert answer.status_code == 200, answer.content
    assert answer.json()["data"]["value"] == 1


# ---------------------------------------------------------------- added by the phase 9 review
@pytest.mark.django_db(transaction=True)
def test_reversing_an_issue_locks_the_requisition_before_the_balances(two_orgs):
    """Issuing locks the requisition, then balances. A reversal that did it the other way round could deadlock."""
    store = Store(two_orgs)
    made = store.approved("10")
    assert store.post(made, "issue", {"picks": [store.pick(made, "4")]}).status_code == 200
    txn = RequisitionIssue.objects.get().transaction
    failed: list[BaseException] = []

    def reverse() -> None:
        try:
            reverse_transaction(txn, store.world.actor, "wrong item")
        except BaseException as error:  # reported by the main thread
            failed.append(error)
        finally:
            connections.close_all()

    thread = threading.Thread(target=reverse)
    with transaction.atomic():
        Requisition.objects.select_for_update().get(pk=made["id"])  # another issue of it, part way
        thread.start()
        time.sleep(2)
        list(InventoryBalance.objects.select_for_update(nowait=True).filter(organization=store.world.org))
    thread.join(timeout=30)
    assert not failed, failed


def test_picking_from_another_stores_place_is_not_found_whatever_it_holds(store):
    made = store.approved("10")
    place = wh.create_location(store.world.actor, store.far, {"code": "Z"})  # holds nothing
    pick = {"line": made["lines"][0]["id"], "location": str(place.pk), "qty": "1"}
    assert store.post(made, "issue", {"picks": [pick]}).status_code == 404


def test_line_quantities_are_guarded_by_the_database(store):
    made = store.approved("10")
    lines = RequisitionLine.objects.filter(requisition_id=made["id"])
    for wrong in ({"approved_base_qty": 11}, {"issued_base_qty": 11}, {"returned_base_qty": 1}):
        with pytest.raises(IntegrityError), transaction.atomic():
            lines.update(**wrong)


def test_a_reversed_issue_gets_a_new_time_to_be_collected(store):
    made = store.approved("10")
    assert store.post(made, "issue").status_code == 200
    Requisition.objects.filter(pk=made["id"]).update(expires_at=timezone.now() - timedelta(days=1))
    reverse_transaction(RequisitionIssue.objects.get().transaction, store.world.actor, "wrong item")
    assert fulfilment.expire_due() == 0 and store.reserved() == 10


def test_an_approver_whose_right_was_taken_away_cannot_lower_quantities(store):
    sent = store.submit("10")
    RoleAssignment.objects.filter(user=store.approver).delete()
    bump_rbac_version(store.world.org.pk)
    body = {"lines": [{"line": sent["lines"][0]["id"], "qty": "4"}]}
    assert store.post(sent, "quantities", body, user=store.approver).status_code in (403, 404)
    assert RequisitionLine.objects.get(requisition_id=sent["id"]).approved_base_qty == 10


def test_the_places_of_a_store_are_shown_only_to_who_works_with_it(store):
    made = store.approved("10")
    seen = client_for(store.asker, store.world.org).get(f"{URL}{made['id']}/").json()
    assert seen["holds"] == []
    assert client_for(store.keeper, store.world.org).get(f"{URL}{made['id']}/").json()["holds"]


def test_the_holding_job_leaves_a_fully_held_requisition_alone(store, monkeypatch):
    store.approved("10")
    taken: list[Any] = []

    def spy(*args: Any) -> Decimal:
        taken.append(args)
        return Decimal(0)

    monkeypatch.setattr(fulfilment, "_hold", spy)
    assert fulfilment.hold_waiting() == 0 and taken == []


def test_a_note_attached_before_the_issue_does_not_confirm_it(store):
    made = store.approved("10")
    signer = store.person([*STORE, "files.attachment.upload", "files.attachment.view"])
    upload = {
        "owner_type": "workflow.requisition", "owner_id": made["id"],
        "file": SimpleUploadedFile("early.pdf", b"%PDF-1.4\n%%EOF\n"),
    }  # fmt: skip
    old = client_for(signer, store.world.org).post("/api/v1/attachments/", upload, format="multipart")
    assert old.status_code == 201, old.content
    assert store.post(made, "issue").status_code == 200
    body = {"attachment": old.json()["id"]}
    assert store.post(made, "handover", body, user=signer).status_code == 404
