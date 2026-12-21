"""The approval endpoints, and adjustments going through the engine (9.1)."""

from __future__ import annotations

import importlib
import uuid
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps

from apps.workflow.models import ApprovalInstance, InstanceStatus
from core.organizations.tests.fixtures import client_for, grant

from ..models import DocumentState, LineDirection, TransferState
from ..services import transfers
from ..services.documents import adjustment
from ..services.documents.drafts import DocumentLine
from .test_approval_engine import Site

pytestmark = pytest.mark.django_db

CHAINS = "/api/v1/approval-workflows/"
APPROVALS = "/api/v1/approvals/"


@pytest.fixture
def site(two_orgs) -> Site:
    return Site(two_orgs)


def call(user: Any, site: Site, method: str, url: str, body: Any = None, key: str | None = None, **headers: str) -> Any:
    client = client_for(user, site.world.org)
    if method != "get":
        headers["Idempotency-Key"] = key or str(uuid.uuid4())
    return getattr(client, method)(url, body, format="json", headers=headers)


def chain(site: Site, **fields: Any) -> dict[str, Any]:
    return {"document_type": "transfer", "name_en": "Chain", "steps": [{"users": [str(site.one.pk)]}], **fields}


def test_chains_are_designed_by_one_who_may_for_the_whole_organization(site):
    admin = site.two_orgs.new_user()
    grant(admin, site.world.org, ["workflow.approval.manage"])
    made = call(admin, site, "post", CHAINS, chain(site))
    assert made.status_code == 201, made.content
    url = f"{CHAINS}{made.json()['id']}/"
    listed = call(admin, site, "get", CHAINS).json()["results"]
    assert {x["document_type"] for x in listed} == {
        "adjustment",
        "custody_writeoff",
        "requisition",
        "transfer",
    }  # with the built-in ones
    assert call(admin, site, "get", url).json()["steps"][0]["users"] == [str(site.one.pk)]
    stale = call(admin, site, "patch", url, {"priority": 5}, **{"If-Match": '"0"'})
    assert stale.status_code in (409, 412)
    changed = call(
        admin, site, "patch", url, {"priority": 5, "steps": [{"permission_holders": True}]},
        **{"If-Match": made.headers["ETag"]},
    )  # fmt: skip
    assert changed.status_code == 200 and changed.json()["steps"][0]["permission_holders"]
    assert call(admin, site, "delete", url).json()["is_active"] is False
    assert call(admin, site, "post", f"{url}reactivate/").json()["is_active"] is True

    narrow = site.person(codes=["workflow.approval.manage"])
    for user in (narrow, site.one):
        assert call(user, site, "get", CHAINS).status_code == 403
        assert call(user, site, "post", CHAINS, chain(site)).status_code == 403
        assert call(user, site, "delete", url).status_code == 403
    wrong: list[dict[str, Any]] = [
        {"document_type": "nothing"},
        {"steps": []},
        {"steps": [{}]},
        {"steps": [{"users": [str(uuid.uuid4())]}]},
        {"conditions": {"colour": "red"}},
        {"conditions": {"min_value": "-1"}},
        {"conditions": {"warehouse_ids": [str(uuid.uuid4())]}},
    ]
    for bad in wrong:
        assert call(admin, site, "post", CHAINS, chain(site, **bad)).status_code == 400, bad


def test_chains_and_approvals_of_another_organization_are_not_found(site):
    admin = site.two_orgs.new_user()
    grant(admin, site.world.org, ["workflow.approval.manage"])
    mine = call(admin, site, "post", CHAINS, chain(site)).json()["id"]
    instance = site.submit(site.transfer())
    stranger = site.two_orgs.new_user()
    grant(stranger, site.two_orgs.b.organization, ["workflow.approval.manage", "inventory.transfer.approve"])
    other = client_for(stranger, site.two_orgs.b.organization)
    assert other.get(f"{CHAINS}{mine}/").status_code == 404
    assert other.get(f"{APPROVALS}{instance.pk}/").status_code == 404
    headers = {"Idempotency-Key": str(uuid.uuid4())}
    answer = other.post(f"{APPROVALS}{instance.pk}/act/", {"action": "APPROVE"}, format="json", headers=headers)
    assert answer.status_code == 404
    assert other.get(f"{APPROVALS}inbox/").json()["results"] == []


def test_submit_wait_answer_and_replay(site):
    transfer = site.transfer()
    body = {"document_type": "transfer", "document_id": str(transfer.pk)}
    assert call(site.person(codes=["inventory.stock.view"]), site, "post", APPROVALS, body).status_code == 403
    assert call(site.person(site.other), site, "post", APPROVALS, body).status_code == 404
    assert call(site.writer, site, "post", APPROVALS, {"document_type": "x"}).status_code == 400
    made = call(site.writer, site, "post", APPROVALS, body)
    assert made.status_code == 201, made.content
    url = f"{APPROVALS}{made.json()['id']}/"

    (row,) = call(site.one, site, "get", f"{APPROVALS}inbox/").json()["results"]
    assert row["document_number"] == transfer.number and row["link"] == f"/transfers/{transfer.pk}"
    assert call(site.writer, site, "get", f"{APPROVALS}inbox/").json()["results"] == []
    assert call(site.writer, site, "get", url).json()["mine"] is False  # their own request: readable
    assert call(site.one, site, "get", url).json()["mine"] is True

    assert call(site.one, site, "post", f"{url}act/", {"action": "MAYBE"}).status_code == 400
    assert call(site.one, site, "post", f"{url}act/", {"action": "REJECT"}).status_code == 400  # no reason
    assert call(site.writer, site, "post", f"{url}act/", {"action": "APPROVE"}).status_code == 422
    assert client_for(site.one, site.world.org).post(f"{url}act/", {}, format="json").status_code == 400  # no key
    key = str(uuid.uuid4())
    done = call(site.one, site, "post", f"{url}act/", {"action": "APPROVE"}, key=key)
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"
    again = call(site.one, site, "post", f"{url}act/", {"action": "APPROVE"}, key=key)
    assert again.status_code == 200 and again.headers["Idempotent-Replayed"] == "true"
    assert call(site.one, site, "post", f"{url}act/", {"action": "APPROVE"}).status_code == 409
    assert site.state(transfer) == TransferState.APPROVED


def draft(site: Site, qty: int = 3) -> Any:
    w = site.world
    line = DocumentLine(item_id=w.item.pk, qty=Decimal(qty), location_id=w.a.pk, direction=LineDirection.OUT)
    return adjustment.create(w.actor, w.org, w.warehouse.pk, {"reason_code": "COUNT_CORRECTION"}, [line])


def post(site: Site, user: Any, document: Any) -> Any:
    document.refresh_from_db()
    url = f"/api/v1/adjustments/{document.pk}/post/"
    return call(user, site, "post", url, **{"If-Match": document.etag})


def test_an_adjustment_is_posted_when_its_chain_is_done(site):
    w = site.world
    site.set("inventory.adjustment_approval", True)
    first = site.person(codes=["inventory.stock.view", "inventory.adjustment.post"])
    second = site.person(codes=["inventory.stock.view", "inventory.adjustment.post"])
    site.chain({"users": [str(first.pk)]}, {"users": [str(second.pk)]}, document_type="adjustment")
    document = draft(site)

    refused = post(site, w.actor, document)
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "second_person_required"
    held = post(site, first, document)
    assert held.status_code == 200 and held.json()["state"] == "DRAFT"
    assert held.json()["warnings"] == ["approval_pending"] and w.on_hand() == 100
    posted = post(site, second, document)
    assert posted.status_code == 200 and posted.json()["state"] == "POSTED", posted.content
    assert w.on_hand() == 97


def test_an_adjustment_approved_in_the_inbox_is_posted_afterwards_and_a_rejected_one_is_cancelled(site):
    w = site.world
    site.set("inventory.adjustment_approval", True)
    checker = site.person(codes=["inventory.stock.view", "inventory.adjustment.post"])
    document = draft(site)
    body = {"document_type": "adjustment", "document_id": str(document.pk)}
    made = call(w.actor, site, "post", APPROVALS, body).json()
    call(checker, site, "post", f"{APPROVALS}{made['id']}/act/", {"action": "APPROVE"})
    assert w.on_hand() == 100  # approval moves nothing
    assert post(site, w.actor, document).json()["state"] == "POSTED" and w.on_hand() == 97

    refused = draft(site)
    body["document_id"] = str(refused.pk)
    made = call(w.actor, site, "post", APPROVALS, body).json()
    answer = {"action": "REJECT", "comment": "Count again"}
    assert call(checker, site, "post", f"{APPROVALS}{made['id']}/act/", answer).status_code == 200
    refused.refresh_from_db()
    assert refused.state == DocumentState.CANCELLED


def test_a_change_to_an_approved_draft_needs_approval_again(site):
    w = site.world
    site.set("inventory.adjustment_approval", True)
    checker = site.person(codes=["inventory.stock.view", "inventory.adjustment.post"])
    document = draft(site)
    body = {"document_type": "adjustment", "document_id": str(document.pk)}
    made = call(w.actor, site, "post", APPROVALS, body).json()
    call(checker, site, "post", f"{APPROVALS}{made['id']}/act/", {"action": "APPROVE"})
    document.refresh_from_db()
    adjustment.update(w.actor, w.org, document.pk, document.etag, {"remarks": "changed"}, None)
    refused = post(site, w.actor, document)
    assert refused.status_code == 422 and w.on_hand() == 100


def test_transfers_approved_before_the_engine_get_a_record(site):
    site.set("inventory.transfer_approval", False)
    transfer = site.transfer()
    transfers.approve(site.one, site.world.org, transfer.pk)
    assert not ApprovalInstance.objects.exists()
    history = importlib.import_module("apps.inventory.migrations.0015_transfer_approval_history")
    history.record(apps, None)
    made = ApprovalInstance.objects.get()
    assert made.status == InstanceStatus.APPROVED and made.document_id == transfer.pk
    assert made.actions.get().actor_id == site.one.pk
    history.forget(apps, None)
    assert not ApprovalInstance.objects.exists()


def test_a_documents_approvals_name_the_people_and_say_whether_one_is_needed(site):
    transfer = site.transfer()
    url = f"{APPROVALS}document/?document_type=transfer&document_id={transfer.pk}&warehouse={site.world.warehouse.pk}"
    assert call(site.writer, site, "get", url).json() == {"needs_approval": True, "results": []}
    site.chain({"users": [str(site.one.pk)]})
    site.submit(transfer)
    (row,) = call(site.writer, site, "get", url).json()["results"]
    assert row["workflow_name"]["en"] == "Chain"
    assert row["steps"][0]["approvers"] == [{"id": str(site.one.pk), "name": site.one.display_name}]
    assert row["steps"][0]["needed"] == 1
    bystander = site.person(codes=["inventory.stock.view"])
    assert call(bystander, site, "get", url).json()["results"] == []
    site.set("inventory.transfer_approval", False)
    assert call(site.writer, site, "get", url).json()["needs_approval"] is False
    assert call(site.writer, site, "get", f"{APPROVALS}document/?document_type=transfer").status_code == 400
    wrong = url.replace("=transfer&", "=nothing&")
    assert call(site.writer, site, "get", wrong).status_code == 400
    inbox = f"{APPROVALS}inbox/?document_type="
    assert len(call(site.one, site, "get", f"{inbox}transfer").json()["results"]) == 1
    assert call(site.one, site, "get", f"{inbox}adjustment").json()["results"] == []


def test_preview_says_who_would_approve_and_asks_nobody(site):
    admin = site.two_orgs.new_user()
    grant(admin, site.world.org, ["workflow.approval.manage"])
    site.chain({"users": [str(site.one.pk), str(site.writer.pk)]}, conditions={"min_value": "100"})
    url = f"{CHAINS}preview/"
    body = {"document_type": "transfer", "warehouse": str(site.world.warehouse.pk), "value": "500",
            "requester": str(site.writer.pk)}  # fmt: skip
    answer = call(admin, site, "post", url, body)
    assert answer.status_code == 200, answer.content
    assert answer.json()["workflow"]["name_en"] == "Chain"
    assert [x["id"] for x in answer.json()["steps"][0]["approvers"]] == [str(site.one.pk)]  # not the requester
    small = call(admin, site, "post", url, {**body, "value": "5"}).json()
    assert small == {"workflow": None, "auto_approved": False, "steps": []}
    assert not ApprovalInstance.objects.exists()
    assert call(site.one, site, "post", url, body).status_code == 403
    assert call(admin, site, "post", url, {**body, "warehouse": str(uuid.uuid4())}).status_code == 404
    assert call(admin, site, "post", url, {"document_type": "transfer"}).status_code == 400


def test_one_documents_approvals_answer_only_for_a_store_the_caller_works_with(site):
    transfer = site.transfer()

    def ask(user: Any, warehouse: Any, client: Any = None) -> Any:
        url = f"{APPROVALS}document/?document_type=transfer&document_id={transfer.pk}&warehouse={warehouse}"
        return client.get(url) if client else call(user, site, "get", url)

    assert ask(site.writer, site.world.warehouse.pk).status_code == 200
    elsewhere = site.person(site.other)
    assert ask(elsewhere, site.world.warehouse.pk).status_code == 404
    assert ask(site.writer, uuid.uuid4()).status_code == 404
    assert ask(None, site.world.warehouse.pk, site.two_orgs.b.client).status_code == 404
    assert call(site.writer, site, "get", f"{APPROVALS}document/").status_code == 400


def test_who_may_take_an_approval_over_is_listed_to_its_approvers_only(site):
    site.chain({"users": [site.one.pk]})
    instance = site.submit(site.transfer())
    url = f"{APPROVALS}{instance.pk}/delegates/"
    assert call(site.one, site, "get", url).json()["results"] == []  # delegation is off
    site.set("workflow.allow_delegation", True)
    found = {x["id"] for x in call(site.one, site, "get", url).json()["results"]}
    assert str(site.two.pk) in found and not found & {str(site.one.pk), str(site.writer.pk)}
    assert call(site.two, site, "get", url).status_code == 403  # may approve, but it does not wait for them
    elsewhere = site.person(site.other)
    assert call(elsewhere, site, "get", url).status_code == 404
    stranger = client_for(site.two_orgs.b.user, site.two_orgs.b.organization)
    assert stranger.get(url).status_code == 404
    done = call(site.one, site, "post", f"{APPROVALS}{instance.pk}/act/",
                {"action": "DELEGATE", "delegate_to": str(site.two.pk)})  # fmt: skip
    assert done.status_code == 200 and done.json()["waiting_on"] == [str(site.two.pk)]
