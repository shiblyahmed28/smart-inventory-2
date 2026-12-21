"""Returns with inspection, adjustments and status changes (6.3): returned stock is not available until inspected,
reasons, the one-step approval, stale and bad input, permission, warehouse scope and organization isolation."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest

from apps.inventory import selectors
from apps.inventory.models import InventoryTransaction, StockDocument
from apps.inventory.services.documents import adjustment, drafts, returns, status_change
from apps.inventory.services.posting import reverse_transaction
from apps.warehouses import services as wh
from core.audit.models import AuditLog
from core.common import events
from core.common.exceptions import ApiError
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry import services as settings_services

from .world import build_world

pytestmark = pytest.mark.django_db
RET, ADJ, STC = "/api/v1/returns/", "/api/v1/adjustments/", "/api/v1/status-changes/"
URLS = [RET, ADJ, STC]


@pytest.fixture
def world(two_orgs) -> Any:
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


def line(world, qty: Any = 5, **extra: Any) -> drafts.DocumentLine:
    values = {"item_id": world.item.pk, "location_id": world.a.pk, "qty": Decimal(qty)}
    return drafts.DocumentLine(**{**values, **extra})


def status(world, code: str) -> uuid.UUID:
    return world.statuses[code].pk


def make(module, world, *lines: drafts.DocumentLine, **header: Any) -> StockDocument:
    if module is returns:
        header.setdefault("counterparty_id", world.receiver.pk)
    else:
        header.setdefault("reason_code", "COUNT_CORRECTION")
    return module.create(world.actor, world.org, world.warehouse.pk, header, lines)


def post(module, world, document: StockDocument, actor: Any = None) -> Any:
    version = str(StockDocument.objects.get(pk=document.pk).version)
    return module.post(actor or world.actor, world.org, document.pk, version, str(uuid.uuid4()))


def inspect(world, document, decision: str, qty: Any = None, key: str | None = None) -> Any:
    first = document.lines.order_by("line_no")[0]
    wanted = [returns.Inspection(first.pk, decision, None if qty is None else Decimal(qty))]
    return returns.inspect(world.actor, world.org, document.pk, wanted, key or str(uuid.uuid4()))


def refused(code: str, call) -> ApiError:
    with pytest.raises(ApiError) as raised:
        call()
    assert raised.value.code == code or any(d["code"] == code for d in raised.value.details), raised.value.details
    return raised.value


def returned(world, qty: Any = 5) -> StockDocument:
    document = make(returns, world, line(world, qty))
    post(returns, world, document)
    return document


# ---------------------------------------------------------------- returns
def test_returned_stock_is_not_available_until_inspected(world):
    document = returned(world)
    assert world.on_hand(status="RETURNED") == 5 and world.on_hand() == 0
    refused("insufficient_stock", lambda: world.issue(1))
    result = inspect(world, document, "AVAILABLE", 3)
    assert result.transaction.txn_type == "STATUS_CHANGE" and result.transaction.source_doc_id == document.pk
    inspect(world, document, "DAMAGED", 1)
    inspect(world, document, "SCRAP_PENDING")
    assert world.on_hand() == 3 and world.on_hand(status="DAMAGED") == 1
    assert world.on_hand(status="SCRAP_PENDING") == 1 and world.on_hand(status="RETURNED") == 0
    assert selectors.ledger_mismatches() == []


def test_no_more_is_inspected_than_waits_and_a_reversed_inspection_waits_again(world):
    document = returned(world)
    before = world.counts()
    refused("over_inspected", lambda: inspect(world, document, "AVAILABLE", 6))
    assert world.counts() == before
    result = inspect(world, document, "AVAILABLE")
    refused("over_inspected", lambda: inspect(world, document, "DAMAGED", 1))
    reverse_transaction(result.transaction, world.actor, "wrong decision")
    assert inspect(world, document, "DAMAGED").transaction and world.on_hand(status="DAMAGED") == 5


def test_only_a_posted_unreversed_return_is_inspected(world):
    draft = make(returns, world, line(world))
    refused("invalid_state", lambda: inspect(world, draft, "AVAILABLE"))
    _, result = post(returns, world, draft)
    reverse_transaction(result.transaction, world.actor, "mistake")
    refused("invalid_state", lambda: inspect(world, draft, "AVAILABLE"))


def test_a_quarantined_return_goes_to_the_quarantine_place(world):
    wanted = line(world, location_id=None, status_id=status(world, "QUARANTINED"))
    document = make(returns, world, wanted)
    place = document.lines.get().location
    assert place is not None and place.system_type == "QUARANTINE"
    refused("invalid", lambda: make(returns, world, line(world, status_id=status(world, "AVAILABLE"))))


def test_a_serialized_unit_comes_back_and_is_inspected(world):
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    unit = world.receive(1, item=camera).transaction.lines.get().unit_id
    world.post("ISSUE", world.line(1, item=camera, source=world.a, unit_id=unit))
    document = make(returns, world, line(world, 1, item_id=camera.pk, unit_id=unit))
    post(returns, world, document)
    inspect(world, document, "AVAILABLE")
    assert world.on_hand(item=camera) == 1 and selectors.ledger_mismatches() == []


# ---------------------------------------------------------------- adjustments
def test_an_adjustment_adds_and_removes_and_needs_a_reason(world):
    world.receive(5)
    lines = line(world, 2, direction="OUT"), line(world, 3, direction="IN", location_id=world.b.pk)
    _, result = post(adjustment, world, make(adjustment, world, *lines))
    assert result.transaction.txn_type == "ADJUSTMENT" and result.transaction.reason_code == "COUNT_CORRECTION"
    assert world.on_hand() == 3 and world.on_hand(world.b) == 3 and selectors.ledger_mismatches() == []
    refused("required", lambda: make(adjustment, world, line(world, direction="IN"), reason_code=""))
    refused("not_found", lambda: make(adjustment, world, line(world, direction="IN"), reason_code="NOPE"))
    refused("required", lambda: make(adjustment, world, line(world)))


def test_a_reason_of_the_wrong_direction_and_missing_stock_are_refused(world):
    document = make(adjustment, world, line(world, direction="IN"), reason_code="THEFT")
    refused("wrong_direction", lambda: post(adjustment, world, document))
    short = make(adjustment, world, line(world, 1, direction="OUT"))
    before = world.counts()
    refused("insufficient_stock", lambda: post(adjustment, world, short))
    assert world.counts() == before


def test_with_approval_on_another_person_posts(two_orgs, world):
    settings_services.set_value(world.actor, "inventory.adjustment_approval", True, organization=world.org)
    document = make(adjustment, world, line(world, direction="IN"))
    refused("second_person_required", lambda: post(adjustment, world, document))
    assert world.on_hand() == 0
    second = two_orgs.new_user()
    grant(second, world.org, ["inventory.adjustment.post"], "ORGANIZATION")
    post(adjustment, world, document, actor=second)
    assert world.on_hand() == 5


# ---------------------------------------------------------------- status changes
def test_a_status_change_moves_quantity_between_statuses_only(world):
    world.receive(5)
    wanted = line(world, 2, status_id=status(world, "AVAILABLE"), to_status_id=status(world, "DAMAGED"))
    document = make(status_change, world, wanted, reason_code="DAMAGE")
    _, result = post(status_change, world, document)
    assert result.transaction.txn_type == "STATUS_CHANGE"
    assert world.on_hand() == 3 and world.on_hand(status="DAMAGED") == 2 and world.on_hand(world.b) == 0
    assert selectors.ledger_mismatches() == []
    too_much = make(status_change, world, line(world, 9, status_id=status(world, "AVAILABLE"),
                                               to_status_id=status(world, "DAMAGED")))  # fmt: skip
    refused("insufficient_stock", lambda: post(status_change, world, too_much))


def test_a_status_change_needs_two_different_statuses_and_a_reason(world):
    same = line(world, status_id=status(world, "AVAILABLE"), to_status_id=status(world, "AVAILABLE"))
    refused("no_change", lambda: make(status_change, world, same))
    refused("required", lambda: make(status_change, world, line(world)))
    other = line(world, status_id=status(world, "AVAILABLE"), to_status_id=status(world, "DAMAGED"))
    refused("required", lambda: make(status_change, world, other, reason_code=""))


# ---------------------------------------------------------------- API
def body(world, url: str, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"item": str(world.item.pk), "location": str(world.a.pk), "qty": "2"}
    head: dict[str, Any] = {"warehouse": str(world.warehouse.pk)}
    if url == RET:
        head["counterparty"] = str(world.receiver.pk)
    else:
        head["reason_code"] = "COUNT_CORRECTION"
    if url == ADJ:
        row["direction"] = "IN"
    if url == STC:
        row.update(status=str(status(world, "AVAILABLE")), to_status=str(status(world, "DAMAGED")))
    return {**head, "lines": [row], **extra}


def headers(version: int | None = None, key: str | None = None) -> dict[str, str]:
    values = {"Idempotency-Key": key or str(uuid.uuid4())}
    if version is not None:
        values["If-Match"] = f'"{version}"'
    return values


def send(client, url, data, **extra):
    return client.post(url, data, format="json", headers=headers(**extra))


@pytest.mark.parametrize("url", URLS)
def test_create_edit_post_and_replay_through_the_api(client, world, url):
    world.receive(5)
    created = send(client, url, body(world, url))
    assert created.status_code == 201, created.content
    pk = created.json()["id"]
    changed = client.patch(f"{url}{pk}/", {"remarks": "ok"}, format="json", headers=headers(1))
    assert changed.status_code == 200, changed.content
    assert client.patch(f"{url}{pk}/", {}, format="json", headers=headers(1)).status_code == 412
    key = str(uuid.uuid4())
    posted = send(client, f"{url}{pk}/post/", {}, version=2, key=key)
    assert posted.status_code == 200, posted.content
    again = send(client, f"{url}{pk}/post/", {}, version=2, key=key)
    assert again.json()["number"] == posted.json()["number"] and posted.json()["state"] == "POSTED"
    assert [x["id"] for x in client.get(url).json()["results"]] == [pk]
    reverse = f"/api/v1/transactions/{posted.json()['transaction']}/reverse/"
    assert send(client, reverse, {"reason": "oops"}).status_code == 201
    assert client.get(f"{url}{pk}/").json()["reversed"] is True and world.on_hand() == 5
    assert selectors.ledger_mismatches() == []


def test_inspection_through_the_api(client, world):
    pk = send(client, RET, body(world, RET)).json()["id"]
    posted = send(client, f"{RET}{pk}/post/", {}, version=1).json()
    line_id = posted["lines"][0]["id"]
    assert posted["lines"][0]["waiting"] == "2.000000"
    data = {"lines": [{"line": line_id, "decision": "AVAILABLE", "qty": "1"}]}
    key = str(uuid.uuid4())
    first = send(client, f"{RET}{pk}/inspect/", data, key=key)
    assert first.status_code == 200 and first.json()["lines"][0]["waiting"] == "1.000000", first.content
    assert send(client, f"{RET}{pk}/inspect/", data, key=key).status_code == 200 and world.on_hand() == 1
    wrong: tuple[dict[str, Any], ...] = ({}, {"lines": []}, {"lines": [{"line": line_id, "decision": "BURN"}]})
    for bad in wrong:
        assert send(client, f"{RET}{pk}/inspect/", bad).status_code == 400, bad
    unknown = {"lines": [{"line": str(uuid.uuid4()), "decision": "DAMAGED"}]}
    assert send(client, f"{RET}{pk}/inspect/", unknown).status_code == 404


@pytest.mark.parametrize("url", URLS)
def test_bad_input_is_400(client, world, url):
    good = body(world, url)
    for data in ({}, {**good, "lines": []}, {**good, "lines": [{**good["lines"][0], "qty": "-1"}]}):
        assert send(client, url, data).status_code == 400, data
    if url != RET:
        assert send(client, url, {**good, "reason_code": ""}).status_code == 400  # no reason
    assert client.post(url, good, format="json").status_code == 400  # no Idempotency-Key
    assert not InventoryTransaction.objects.exists()


def limited(two_orgs, *codes, warehouses):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


@pytest.mark.parametrize("url", URLS)
def test_permission_scope_and_organization(two_orgs, world, url):
    pk = send(two_orgs.a.client, url, body(world, url)).json()["id"]
    reader = limited(two_orgs, "inventory.stock.view", warehouses=[world.warehouse.pk])
    assert send(reader, url, body(world, url)).status_code == 403
    assert send(reader, f"{url}{pk}/post/", {}, version=1).status_code == 403
    assert reader.delete(f"{url}{pk}/", headers=headers(1)).status_code == 403
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    codes = ("inventory.stock.view", "inventory.return.post", "inventory.adjustment.post", "inventory.status.change")
    build_world(two_orgs.b.user, two_orgs.b.organization)
    for other in (limited(two_orgs, *codes, warehouses=[far.pk]), two_orgs.b.client):
        assert other.get(f"{url}{pk}/").status_code == 404
        assert send(other, f"{url}{pk}/post/", {}, version=1).status_code == 404
        assert other.patch(f"{url}{pk}/", {}, format="json", headers=headers(1)).status_code == 404
        assert other.delete(f"{url}{pk}/", headers=headers(1)).status_code == 404
        assert other.get(url).json()["results"] == []
        if url == RET:
            wanted = {"lines": [{"line": str(uuid.uuid4()), "decision": "DAMAGED"}]}
            assert send(other, f"{url}{pk}/inspect/", wanted).status_code == 404
    if url == RET:
        assert send(reader, f"{url}{pk}/inspect/", {}).status_code == 403


# ---------------------------------------------------------------- audit of phase 6
def test_an_adjustment_announces_itself_and_its_changes_are_audited(world, django_capture_on_commit_callbacks):
    seen: list[dict] = []
    events.subscribe("inventory.adjusted", lambda **payload: seen.append(payload))
    world.receive(5)
    document = make(adjustment, world, line(world, 2, direction="OUT"))
    adjustment.cancel(world.actor, world.org, document.pk, "1")
    with django_capture_on_commit_callbacks(execute=True):
        post(adjustment, world, make(adjustment, world, line(world, 1, direction="OUT")))
    assert len(seen) == 1
    seen.clear()
    with django_capture_on_commit_callbacks(execute=True):
        returned(world, 1)  # posts a return
    assert seen == []
    done = set(AuditLog.objects.filter(action__startswith="inventory.").values_list("action", flat=True))
    assert done >= {
        "inventory.adjustment.created",
        "inventory.adjustment.cancelled",
        "inventory.adjustment.posted",
        "inventory.return.created",
        "inventory.return.posted",
    }


# ---------------------------------------------------------------- review of phase 6
def test_in_transit_stock_is_moved_only_by_its_transfer(world):
    transit = world.warehouse.locations.get(system_type="IN_TRANSIT")
    move = line(world, status_id=status(world, "IN_TRANSIT"), to_status_id=status(world, "AVAILABLE"))
    refused("in_transit", lambda: make(status_change, world, move, reason_code="DAMAGE"))
    there = line(world, direction="OUT", location_id=transit.pk, status_id=status(world, "IN_TRANSIT"))
    refused("in_transit", lambda: make(adjustment, world, there))
    refused("in_transit", lambda: make(adjustment, world, line(world, direction="IN", location_id=transit.pk)))


@pytest.mark.parametrize("code", ["LOST", "DISPOSED"])
def test_a_status_change_cannot_write_stock_off(world, code):
    wanted = line(world, status_id=status(world, "AVAILABLE"), to_status_id=status(world, code))
    refused("write_off", lambda: make(status_change, world, wanted, reason_code="DAMAGE"))


def test_whoever_ever_edited_an_adjustment_cannot_be_its_second_person(two_orgs, world):
    settings_services.set_value(world.actor, "inventory.adjustment_approval", True, organization=world.org)
    other, third = two_orgs.new_user(), two_orgs.new_user()
    for user in (other, third):
        grant(user, world.org, ["inventory.adjustment.post"], "ORGANIZATION")
    document = make(adjustment, world, line(world, 1, direction="IN"))
    adjustment.update(other, world.org, document.pk, "1", {}, [line(world, 9, direction="IN")])
    adjustment.update(world.actor, world.org, document.pk, "2", {"remarks": "ok"}, None)
    refused("second_person_required", lambda: post(adjustment, world, document, actor=other))
    post(adjustment, world, document, actor=third)
    assert world.on_hand() == 9
