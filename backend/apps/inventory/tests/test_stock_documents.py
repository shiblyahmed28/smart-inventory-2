"""Stock in and stock out documents (6.2): drafts that reserve nothing, posting through the posting service,
validation at posting (location status, item policy, capacity), stale versions, replay, reversal, and the
endpoints' permission, warehouse scope, organization isolation and bad input."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Any

import pytest

from apps.inventory import selectors
from apps.inventory.models import InventoryLot, InventoryTransaction, InventoryUnit, StockDocument
from apps.inventory.services.documents import drafts, opening, stock_in, stock_out
from apps.inventory.services.posting import reverse_transaction
from apps.warehouses import services as wh
from core.audit.models import AuditLog
from core.common import events
from core.common.exceptions import ApiError, ValidationFailed
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry import services as settings_services

from .world import build_world

pytestmark = pytest.mark.django_db
IN = "/api/v1/stock-in/"
OUT = "/api/v1/stock-out/"


@pytest.fixture
def world(two_orgs) -> Any:
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


def line(world, qty: Any = 5, **extra: Any) -> drafts.DocumentLine:
    values = {"item_id": world.item.pk, "location_id": world.a.pk, "qty": Decimal(qty)}
    return drafts.DocumentLine(**{**values, **extra})


def make_in(world, *lines: drafts.DocumentLine, **header: Any) -> StockDocument:
    return stock_in.create(world.actor, world.org, world.warehouse.pk, header, lines or (line(world),))


def make_out(world, *lines: drafts.DocumentLine, **header: Any) -> StockDocument:
    header.setdefault("counterparty_id", world.receiver.pk)
    return stock_out.create(world.actor, world.org, world.warehouse.pk, header, lines or (line(world),))


def post(world, document: StockDocument, key: str | None = None) -> Any:
    module = stock_in if document.kind == "STOCK_IN" else stock_out
    version = str(StockDocument.objects.get(pk=document.pk).version)
    return module.post(world.actor, world.org, document.pk, version, key or str(uuid.uuid4()))


def refused(code: str, call) -> ApiError:
    with pytest.raises(ApiError) as raised:
        call()
    assert raised.value.code == code or any(d["code"] == code for d in raised.value.details), raised.value.details
    return raised.value


# ---------------------------------------------------------------- service
def test_a_draft_moves_and_reserves_nothing_and_posting_receives_it(world):
    before = world.counts()
    document = make_in(world, line(world, unit_cost=Decimal("10")), reference_no="CH-1", remarks="first")
    assert document.state == "DRAFT" and document.number == "" and world.counts() == before
    posted, result = post(world, document)
    txn = result.transaction
    assert posted.state == "POSTED" and posted.number == txn.number and txn.number.startswith("RCV-")
    assert (txn.txn_type, txn.source_doc_type, txn.source_doc_id) == ("RECEIPT", "inventory.stock_in", document.pk)
    assert world.on_hand() == 5 and txn.total_value == 50 and selectors.ledger_mismatches() == []


def test_an_issue_takes_stock_for_a_receiver(world):
    world.receive(5)
    document = make_out(world, line(world, 3), purpose="Office use")
    assert world.on_hand() == 5
    _, result = post(world, document)
    assert result.transaction.number.startswith("ISS-") and result.transaction.counterparty_id == world.receiver.pk
    assert world.on_hand() == 2 and selectors.ledger_mismatches() == []


def test_an_issue_needs_a_receiver(world):
    refused("required", lambda: make_out(world, counterparty_id=None))


def test_a_receiver_deactivated_later_stops_posting_not_editing(world):
    document = make_out(world)
    type(world.receiver).objects.filter(pk=world.receiver.pk).update(is_active=False)
    changed = stock_out.update(world.actor, world.org, document.pk, "1", {"remarks": "later"}, None)
    assert changed.remarks == "later"
    refused("inactive", lambda: post(world, document))
    refused(
        "required", lambda: stock_out.update(world.actor, world.org, document.pk, "2", {"counterparty_id": None}, None)
    )


def test_insufficient_stock_writes_nothing_and_leaves_the_draft(world):
    world.receive(2)
    document = make_out(world, line(world, 3))
    before = world.counts()
    refused("insufficient_stock", lambda: post(world, document))
    document.refresh_from_db()
    assert document.state == "DRAFT" and document.transaction is None and world.counts() == before


def test_a_line_without_a_location_goes_to_the_default_or_receiving_place(world):
    document = make_in(world, line(world, location_id=None))
    place = document.lines.get().location
    assert place is not None and place.system_type == "RECEIVING"
    wh.create_item_policy(world.actor, world.warehouse, {"item": world.item.pk, "default_location": world.b.pk})
    assert make_in(world, line(world, location_id=None)).lines.get().location_id == world.b.pk


def test_an_issue_line_without_a_location_cannot_be_posted(world):
    document = make_out(world, line(world, location_id=None))
    refused("required", lambda: post(world, document))


def test_a_blocked_location_is_rejected(world):
    document = make_in(world)
    wh.set_location_status(world.actor, world.a, "BLOCKED")
    refused("location_not_postable", lambda: post(world, document))


def test_a_disallowed_item_is_rejected(world):
    document = make_in(world)
    wh.create_item_policy(world.actor, world.warehouse, {"item": world.item.pk, "is_allowed": False})
    refused("item_not_allowed", lambda: post(world, document))


def test_capacity_refuses_when_hard_and_warns_when_soft(world):
    wh.update_location(world.actor, world.a, {"capacity_qty": Decimal(3), "capacity_uom": world.each.pk})
    document = make_in(world)
    settings_services.set_value(world.actor, "inventory.capacity_check", "HARD", organization=world.org)
    refused("capacity_exceeded", lambda: post(world, document))
    assert world.on_hand() == 0
    settings_services.set_value(world.actor, "inventory.capacity_check", "SOFT", organization=world.org)
    _, result = post(world, document)
    assert result.warnings and result.warnings[0].startswith("capacity_exceeded:") and world.on_hand() == 5


def test_a_stale_version_is_412_and_changes_nothing(world):
    document = make_in(world)
    stock_in.update(world.actor, world.org, document.pk, "1", {"remarks": "one"}, None)
    refused("precondition_failed", lambda: stock_in.update(world.actor, world.org, document.pk, "1", {}, None))
    refused("precondition_failed", lambda: stock_in.cancel(world.actor, world.org, document.pk, None))
    refused("precondition_failed", lambda: stock_in.post(world.actor, world.org, document.pk, "1", "k" * 36))
    document.refresh_from_db()
    assert document.remarks == "one" and document.version == 2


def test_a_posted_or_cancelled_document_is_not_changed(world):
    document = make_in(world)
    post(world, document)
    refused("invalid_state", lambda: stock_in.update(world.actor, world.org, document.pk, "2", {}, None))
    refused("invalid_state", lambda: post(world, document))
    other = make_in(world)
    cancelled = stock_in.cancel(world.actor, world.org, other.pk, "1")
    assert cancelled.state == "CANCELLED"
    refused("invalid_state", lambda: post(world, cancelled))


def test_a_document_of_the_other_kind_is_not_found(world):
    document = make_in(world)
    refused("not_found", lambda: stock_out.cancel(world.actor, world.org, document.pk, "1"))


def test_reversing_the_transaction_puts_the_stock_back(world):
    world.receive(5)
    _, result = post(world, make_out(world, line(world, 2)))
    reverse_transaction(result.transaction, world.actor, "wrong receiver")
    assert world.on_hand() == 5 and selectors.ledger_mismatches() == []


def test_lots_and_units_are_captured_and_issued(world):
    pen = world.new_item("Pen lot", tracking_mode="LOT")
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    day = datetime.date(2030, 1, 31)
    document = make_in(
        world,
        line(world, item_id=pen.pk, lot_no="L-1", expiry_date=day),
        line(world, 1, item_id=camera.pk, serial_no="SN-1"),
    )
    assert not InventoryLot.objects.filter(item=pen).exists()  # made only by posting
    post(world, document)
    lot = InventoryLot.objects.get(item=pen)
    unit = InventoryUnit.objects.get(item=camera)
    assert lot.expiry_date == day and unit.serial_no == "SN-1"
    taken = line(world, 2, item_id=pen.pk, lot_id=lot.pk), line(world, 1, item_id=camera.pk, unit_id=unit.pk)
    post(world, make_out(world, *taken))
    assert world.on_hand(item=pen) == 3 and world.on_hand(item=camera) == 0
    refused("wrong_item", lambda: make_out(world, line(world, item_id=camera.pk, lot_id=lot.pk)))


def test_posting_publishes_received_and_issued(world, django_capture_on_commit_callbacks):
    seen: list[str] = []
    events.subscribe("inventory.received", lambda **_: seen.append("received"))
    events.subscribe("inventory.issued", lambda **_: seen.append("issued"))
    with django_capture_on_commit_callbacks(execute=True):
        post(world, make_in(world))
        post(world, make_out(world, line(world, 1)))
    assert seen == ["received", "issued"]


# ---------------------------------------------------------------- API
def body(world, **extra: Any) -> dict[str, Any]:
    row = {"item": str(world.item.pk), "location": str(world.a.pk), "qty": "5", "unit_cost": "10"}
    return {"warehouse": str(world.warehouse.pk), "lines": [row], **extra}


def headers(version: int | str | None = None, key: str | None = None) -> dict[str, str]:
    values = {"Idempotency-Key": key or str(uuid.uuid4())}
    if version is not None:
        values["If-Match"] = f'"{version}"'
    return values


def send(client, url, data, **extra):
    return client.post(url, data, format="json", headers=headers(**extra))


def test_a_stock_in_through_the_api(client, world):
    created = send(client, IN, body(world))
    assert created.status_code == 201, created.content
    pk, etag = created.json()["id"], created["ETag"]
    assert etag == '"1"' and created.json()["state"] == "DRAFT"
    assert created.json()["lines"][0]["unit_cost"] == "10.000000"
    changed = client.patch(f"{IN}{pk}/", {"remarks": "checked"}, format="json", headers=headers(1))
    assert changed.status_code == 200 and changed["ETag"] == '"2"', changed.content
    stale = client.patch(f"{IN}{pk}/", {"remarks": "late"}, format="json", headers=headers(1))
    assert stale.status_code == 412
    key = str(uuid.uuid4())
    posted = send(client, f"{IN}{pk}/post/", {}, version=2, key=key)
    assert posted.status_code == 200, posted.content
    assert posted.json()["state"] == "POSTED" and posted.json()["number"].startswith("RCV-")
    again = send(client, f"{IN}{pk}/post/", {}, version=2, key=key)
    assert again.status_code == 200 and again.json()["number"] == posted.json()["number"]
    assert InventoryTransaction.objects.count() == 1 and world.on_hand() == 5
    listed = client.get(IN, {"state": "POSTED"}).json()["results"]
    assert [x["id"] for x in listed] == [pk] and listed[0]["total_value"] == "50.000000"
    assert client.get(f"{IN}{pk}/").json()["number"] == posted.json()["number"]
    reversal = send(client, f"/api/v1/transactions/{posted.json()['transaction']}/reverse/", {"reason": "oops"})
    assert reversal.status_code == 201
    assert client.get(f"{IN}{pk}/").json()["reversed"] is True and world.on_hand() == 0


def test_a_stock_out_through_the_api_hints_what_is_available(client, world):
    world.receive(7)
    data = {**body(world), "counterparty": str(world.receiver.pk)}
    created = send(client, OUT, data)
    assert created.status_code == 201, created.content
    assert created.json()["lines"][0]["available"] == "7.000000" and created.json()["lines"][0]["unit_cost"] is None
    pk = created.json()["id"]
    posted = send(client, f"{OUT}{pk}/post/", {}, version=1)
    assert posted.status_code == 200 and posted.json()["lines"][0]["available"] is None and world.on_hand() == 2
    other = send(client, OUT, data).json()["id"]
    short = send(client, f"{OUT}{other}/post/", {}, version=1)
    assert short.status_code == 422 and short.json()["error"]["code"] == "insufficient_stock"
    gone = client.delete(f"{OUT}{other}/", headers=headers(1))
    assert gone.status_code == 200 and gone.json()["state"] == "CANCELLED"


@pytest.mark.parametrize("url", [IN, OUT])
def test_bad_input_is_400(client, world, url):
    extra = {"counterparty": str(world.receiver.pk)}
    for data in (
        {},
        {**body(world), **extra, "lines": []},
        {**body(world), **extra, "lines": [{"item": str(world.item.pk), "qty": "0"}]},
        {**body(world), **extra, "lines": [{"item": str(world.item.pk), "qty": "abc"}]},
    ):
        assert send(client, url, data).status_code == 400, data
    assert client.post(url, {**body(world), **extra}, format="json").status_code == 400  # no Idempotency-Key
    pk = send(client, url, {**body(world), **extra}).json()["id"]
    bad = client.patch(f"{url}{pk}/", {"lines": [{"qty": "1"}]}, format="json", headers=headers(1))
    assert bad.status_code == 400, bad.content
    assert not InventoryTransaction.objects.exists()


def limited(two_orgs, *codes, warehouses):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


@pytest.mark.parametrize("url", [IN, OUT])
def test_without_the_permission_it_is_403(two_orgs, world, url):
    pk = send(two_orgs.a.client, url, {**body(world), "counterparty": str(world.receiver.pk)}).json()["id"]
    reader = limited(two_orgs, "inventory.stock.view", warehouses=[world.warehouse.pk])
    assert send(reader, url, body(world)).status_code == 403
    assert send(reader, f"{url}{pk}/post/", {}, version=1).status_code == 403
    assert reader.patch(f"{url}{pk}/", {}, format="json", headers=headers(1)).status_code == 403
    assert reader.delete(f"{url}{pk}/", headers=headers(1)).status_code == 403
    seen = reader.get(f"{url}{pk}/")
    assert seen.status_code == 200 and seen.json()["lines"][0]["unit_cost"] is None
    nobody = limited(two_orgs, "masterdata.item.view", warehouses=[world.warehouse.pk])
    assert nobody.get(url).status_code == 403 and nobody.get(f"{url}{pk}/").status_code == 403


@pytest.mark.parametrize("url", [IN, OUT])
def test_outside_the_scope_or_organization_is_404(two_orgs, world, url):
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    mine = send(two_orgs.a.client, url, {**body(world), "counterparty": str(world.receiver.pk)}).json()["id"]
    local = limited(two_orgs, "inventory.stock.view", "inventory.stock_in.post", "inventory.stock_out.post",
                    warehouses=[far.pk])  # fmt: skip
    theirs = build_world(two_orgs.b.user, two_orgs.b.organization)
    for other in (local, two_orgs.b.client):
        assert other.get(f"{url}{mine}/").status_code == 404
        assert send(other, f"{url}{mine}/post/", {}, version=1).status_code == 404
        assert other.patch(f"{url}{mine}/", {}, format="json", headers=headers(1)).status_code == 404
        assert other.delete(f"{url}{mine}/", headers=headers(1)).status_code == 404
        assert other.get(url).json()["results"] == []
    assert send(local, url, {**body(world), "counterparty": str(world.receiver.pk)}).status_code == 404
    for wrong in (
        {**body(theirs), "counterparty": str(world.receiver.pk)},
        {**body(world), "counterparty": str(world.receiver.pk), "lines": [{"item": str(theirs.item.pk), "qty": "1"}]},
    ):
        assert send(two_orgs.a.client, url, wrong).status_code == 404, wrong


def test_the_warehouse_scope_decides_who_attaches_files(two_orgs, world):
    document = make_in(world)
    codes = ("inventory.stock.view", "files.attachment.view", "files.attachment.upload")
    params = {"owner_type": "inventory.stockdocument", "owner_id": str(document.pk)}
    near = limited(two_orgs, *codes, warehouses=[world.warehouse.pk])
    assert near.get("/api/v1/attachments/", params).status_code == 200
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    assert limited(two_orgs, *codes, warehouses=[far.pk]).get("/api/v1/attachments/", params).status_code == 404


# ---------------------------------------------------------------- audit of phase 6
def test_every_change_of_a_document_is_audited(world):
    document = make_out(world)
    stock_out.update(world.actor, world.org, document.pk, "1", {"remarks": "changed"}, None)
    stock_out.cancel(world.actor, world.org, document.pk, "2")
    world.receive(5)
    post(world, make_out(world))
    post(world, make_in(world))
    done = set(AuditLog.objects.filter(action__startswith="inventory.stock_").values_list("action", flat=True))
    assert done >= {
        "inventory.stock_out.created",
        "inventory.stock_out.updated",
        "inventory.stock_out.cancelled",
        "inventory.stock_out.posted",
        "inventory.stock_in.created",
        "inventory.stock_in.posted",
    }


def test_the_same_key_with_another_body_is_409(client, world):
    key = str(uuid.uuid4())
    assert send(client, IN, body(world), key=key).status_code == 201
    assert send(client, IN, body(world, remarks="other"), key=key).status_code == 409
    assert StockDocument.objects.count() == 1


def test_opening_stock_is_not_put_in_transit(world):
    transit = world.warehouse.locations.get(system_type="IN_TRANSIT")
    line = opening.OpeningLine(item_id=world.item.pk, location_id=transit.pk, qty=Decimal(1), unit_cost=Decimal(1))
    with pytest.raises(ValidationFailed) as raised:
        opening.post_opening(world.actor, world.org, world.warehouse.pk, [line], str(uuid.uuid4()))
    assert raised.value.details[0]["code"] == "in_transit"


def test_a_line_remembers_how_it_was_entered(world):
    document = stock_in.create(
        world.actor,
        world.org,
        world.warehouse.pk,
        {},
        [
            drafts.DocumentLine(
                item_id=world.item.pk, qty=Decimal(2), identification_method="SCAN", scanned_values=("A", "A")
            )
        ],
    )
    line = document.lines.get()
    assert (line.identification_method, line.scanned_values) == ("SCAN", ["A", "A"])
