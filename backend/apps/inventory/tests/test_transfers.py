"""Reservations and transfers (6.5): what leaves a warehouse is on the road until the other one has it."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.db import connections
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.inventory import selectors
from apps.inventory.models import InventoryBalance, StockReservation
from apps.inventory.services import reservations, transfers
from apps.inventory.services.posting import reverse_transaction
from apps.warehouses import services as wh
from core.common import events
from core.common.exceptions import InvalidState, UnprocessableError
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry import services as settings_services

from .world import World, build_world

pytestmark = pytest.mark.django_db
URL = "/api/v1/stock-transfers/"
RESERVATIONS = "/api/v1/reservations/"


@dataclass
class Road:
    world: World
    far: Any  # the destination warehouse
    shelf: Any  # a place in it
    transit: Any
    landing: Any  # its receiving location


def build_road(world: World) -> Road:
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Depot"})
    shelf = wh.create_location(world.actor, far, {"code": "S"})
    system = {x.system_type: x for x in far.locations.all() if x.system_type}
    return Road(world, far, shelf, system["IN_TRANSIT"], system["RECEIVING"])


@pytest.fixture
def road(two_orgs) -> Road:
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    world.receive(20)
    return build_road(world)


def key() -> str:
    return str(uuid.uuid4())


def held(road: Road) -> tuple[Decimal, Decimal]:
    row = InventoryBalance.objects.get(organization=road.world.org, location=road.world.a, item=road.world.item)
    return row.on_hand, row.reserved


def stock(road: Road, place: Any, status: str = "AVAILABLE") -> Decimal:
    return road.world.on_hand(place, status=status)


def draft(road: Road, qty: Any = 10, **extra: Any):
    w = road.world
    line = transfers.TransferLine(w.item.pk, Decimal(qty), w.a.pk, **extra)
    return transfers.create(w.actor, w.org, w.warehouse.pk, road.far.pk, {}, [line])


def sent(road: Road, qty: Any = 10):
    w = road.world
    transfer, _ = transfers.dispatch(w.actor, w.org, draft(road, qty).pk, key())
    return transfer


def receive(road: Road, transfer: Any, qty: Any = None, **extra: Any):
    w = road.world
    line = transfer.lines.get()
    part = transfers.Part(line.pk, None if qty is None else Decimal(qty), **extra)
    return transfers.receive(w.actor, w.org, transfer.pk, [part], key())


def resolve(road: Road, transfer: Any, action: str):
    w = road.world
    return transfers.resolve_discrepancy(w.actor, w.org, transfer.pk, action, [], key())


def left(transfer: Any) -> Decimal:
    return selectors.outstanding(selectors.transfer_totals(transfer).get(transfer.lines.get().pk))


def verified() -> None:
    assert selectors.ledger_mismatches() == []


def test_dispatch_receive_and_write_off_leave_the_right_balances(road):
    transfer = sent(road)
    assert transfer.state == "DISPATCHED" and transfer.number.startswith("TRF-")
    assert stock(road, road.world.a) == 10 and stock(road, road.transit, "IN_TRANSIT") == 10
    transfer, _ = receive(road, transfer, 6, location_id=road.shelf.pk)
    assert transfer.state == "PARTIALLY_RECEIVED" and left(transfer) == 4
    assert stock(road, road.shelf) == 6 and stock(road, road.transit, "IN_TRANSIT") == 4
    assert [x["qty"] for x in selectors.in_transit(road.world.org, None)] == [Decimal(4)]
    transfer, result = resolve(road, transfer, transfers.WRITE_OFF)
    assert transfer.state == "CLOSED" and result.transaction.txn_type == "ADJUSTMENT"
    assert result.transaction.reason_code == "THEFT" and left(transfer) == 0
    assert stock(road, road.transit, "IN_TRANSIT") == 0 and selectors.in_transit(road.world.org, None) == []
    verified()


def test_a_shortage_can_go_back_and_a_full_delivery_is_received(road):
    transfer = sent(road)
    transfer, _ = receive(road, transfer, 6)
    assert stock(road, road.landing) == 6  # no place named: the receiving location
    transfer, _ = resolve(road, transfer, transfers.RETURN)
    assert transfer.state == "CLOSED" and stock(road, road.world.a) == 14
    other = sent(road, 3)
    other, _ = receive(road, other, status_code="DAMAGED", location_id=road.shelf.pk)
    assert other.state == "RECEIVED" and stock(road, road.shelf, "DAMAGED") == 3
    verified()


def test_sending_or_receiving_too_much_writes_nothing(road):
    with pytest.raises(UnprocessableError) as refused:
        sent(road, 21)
    assert refused.value.code == "insufficient_stock"
    assert stock(road, road.world.a) == 20 and stock(road, road.transit, "IN_TRANSIT") == 0
    transfer = sent(road, 5)
    with pytest.raises(UnprocessableError) as over:
        receive(road, transfer, 6)
    assert over.value.code == "over_received" and stock(road, road.transit, "IN_TRANSIT") == 5
    receive(road, transfer)
    transfer.refresh_from_db()
    with pytest.raises(InvalidState):
        receive(road, transfer)
    verified()


def test_approval_reserves_cancel_releases_and_dispatch_consumes(road, two_orgs):
    w = road.world
    approver = two_orgs.new_user()  # nobody approves what they wrote themselves (9.1)
    grant(approver, w.org, ["inventory.transfer.approve"])
    settings_services.set_value(w.actor, "inventory.transfer_approval", True, organization=w.org)
    first = draft(road, 8)
    with pytest.raises(UnprocessableError) as refused:
        transfers.dispatch(w.actor, w.org, first.pk, key())
    assert refused.value.code == "approval_required"
    transfers.approve(approver, w.org, first.pk)
    assert held(road) == (20, 8)
    with pytest.raises(UnprocessableError):  # the held stock cannot be issued to anyone else
        w.issue(13)
    second = draft(road, 12)
    transfers.approve(approver, w.org, second.pk)
    assert held(road) == (20, 20)
    transfers.cancel(w.actor, w.org, first.pk)
    assert held(road) == (20, 12)
    transfers.dispatch(w.actor, w.org, second.pk, key())
    assert held(road) == (8, 0)
    assert StockReservation.objects.get(source_doc_id=second.pk).state == "CONSUMED"
    third = draft(road, 9)
    with pytest.raises(UnprocessableError) as short:
        transfers.approve(approver, w.org, third.pk)
    assert short.value.code == "insufficient_stock" and held(road) == (8, 0)
    verified()


def test_reversals_take_the_transfer_back_in_order(road):
    w = road.world
    transfer = sent(road)
    dispatch_txn = transfer.events.get().transaction
    transfer, arrived = receive(road, transfer, 4)
    with pytest.raises((InvalidState, UnprocessableError)):  # the goods were already partly received
        reverse_transaction(dispatch_txn, w.actor, "wrong")
    reverse_transaction(arrived.transaction, w.actor, "not so")
    transfer.refresh_from_db()
    assert transfer.state == "DISPATCHED" and left(transfer) == 10
    dispatch_txn.refresh_from_db()
    reverse_transaction(dispatch_txn, w.actor, "not sent")
    transfer.refresh_from_db()
    assert transfer.state == "DRAFT" and transfer.dispatched_at is None and stock(road, w.a) == 20
    verified()


def test_a_partly_received_dispatch_is_not_reversed_even_with_other_stock_in_transit(road):
    w = road.world
    other = sent(road, 5)
    transfer = sent(road, 5)
    receive(road, transfer, 2)
    with pytest.raises(InvalidState):
        reverse_transaction(transfer.events.get(kind="DISPATCH").transaction, w.actor, "wrong")
    assert stock(road, road.transit, "IN_TRANSIT") == 8 and left(other) == 5
    verified()


def test_reservations_by_hand_expire_and_release(road):
    w = road.world
    past = timezone.now() - timedelta(minutes=1)
    [row] = reservations.reserve(w.actor, w.org, [reservations.Hold(w.a.pk, w.item.pk, Decimal(5))], expires_at=past)
    reservations.reserve(w.actor, w.org, [reservations.Hold(w.a.pk, w.item.pk, Decimal(2))])
    assert held(road) == (20, 7)
    assert reservations.expire_due() == 1 and reservations.expire_due() == 0
    row.refresh_from_db()
    assert row.state == "EXPIRED" and held(road) == (20, 2)
    with pytest.raises(InvalidState):
        reservations.release(w.actor, w.org, row.pk)


def in_threads(work, count: int = 2) -> list[Any]:
    def run(number: int) -> Any:
        try:
            return work(number)
        except Exception as error:  # the test looks at what each got
            return error
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(run, range(count)))


@pytest.mark.django_db(transaction=True)
def test_two_reservations_at_once_never_hold_more_than_is_there(road):
    w = road.world
    hold = reservations.Hold(w.a.pk, w.item.pk, Decimal(15))
    results = in_threads(lambda _: reservations.reserve(w.actor, w.org, [hold]))
    assert sorted(isinstance(x, UnprocessableError) for x in results) == [False, True]
    assert held(road) == (20, 15)


@pytest.mark.django_db(transaction=True)
def test_two_dispatches_at_once_one_wins(road):
    w = road.world
    pair = [draft(road, 15), draft(road, 15)]
    results = in_threads(lambda n: transfers.dispatch(w.actor, w.org, pair[n].pk, key()))
    assert sorted(isinstance(x, UnprocessableError) for x in results) == [False, True]
    assert stock(road, w.a) == 5 and stock(road, road.transit, "IN_TRANSIT") == 15
    verified()


# ---------------------------------------------------------------- the API
def body(road: Road, qty: str = "10", **extra: Any) -> dict[str, Any]:
    w = road.world
    return {
        "source_warehouse": str(w.warehouse.pk),
        "destination_warehouse": str(road.far.pk),
        "lines": [{"item": str(w.item.pk), "qty": qty, "from_location": str(w.a.pk)}],
        **extra,
    }


def send(client, url: str, data: Any = None, idem: str | None = None, **headers: str):
    return client.post(url, data or {}, format="json", HTTP_IDEMPOTENCY_KEY=idem or key(), **headers)


def test_the_whole_road_over_the_api_and_a_replay_posts_once(two_orgs, road):
    client = two_orgs.a.client
    made = send(client, URL, body(road, reference_no="CH-9"))
    assert made.status_code == 201 and made["ETag"] == '"1"'
    url = f"{URL}{made.json()['id']}/"
    changed = client.patch(url, {"remarks": "by truck"}, format="json", HTTP_IF_MATCH='"1"', HTTP_IDEMPOTENCY_KEY=key())
    assert changed.json()["remarks"] == "by truck"
    assert client.patch(url, {}, format="json", HTTP_IF_MATCH='"1"', HTTP_IDEMPOTENCY_KEY=key()).status_code == 412
    assert send(client, f"{url}approve/").json()["state"] == "APPROVED"
    idem = key()
    first = send(client, f"{url}dispatch/", idem=idem)
    assert first.status_code == 200 and send(client, f"{url}dispatch/", idem=idem).json() == first.json()
    assert stock(road, road.world.a) == 10
    line = first.json()["lines"][0]
    assert line["outstanding"] == "10.000000"
    listed = client.get(f"{URL}in-transit/").json()
    assert [x["qty"] for x in listed] == ["10.000000"]
    got = send(client, f"{url}receive/", {"lines": [{"line": line["id"], "qty": "7"}]}).json()
    assert got["state"] == "PARTIALLY_RECEIVED" and got["lines"][0]["received"] == "7.000000"
    closed = send(client, f"{url}resolve-discrepancy/", {"action": "RETURN"}).json()
    assert closed["state"] == "CLOSED" and [x["kind"] for x in closed["history"]] == ["DISPATCH", "RECEIVE", "RETURN"]
    assert client.get(URL, {"state": "CLOSED", "search": "CH-9"}).json()["count"] == 1
    spare = send(client, URL, body(road, "1")).json()["id"]
    assert send(client, f"{URL}{spare}/cancel/").json()["state"] == "CANCELLED"
    verified()


def test_bad_input_is_400(two_orgs, road):
    client = two_orgs.a.client
    assert send(client, URL, {}).status_code == 400
    assert send(client, URL, body(road, "0")).status_code == 400
    assert send(client, URL, body(road, destination_warehouse=str(road.world.warehouse.pk))).status_code == 400
    assert client.get(URL, {"state": "NOPE"}).status_code == 400
    transfer = sent(road, 2)
    assert send(client, f"{URL}{transfer.pk}/resolve-discrepancy/", {"action": "KEEP"}).status_code == 400
    assert send(client, f"{URL}{transfer.pk}/receive/", {"lines": [{"qty": "1"}]}).status_code == 400
    assert send(client, f"{URL}{transfer.pk}/dispatch/").status_code == 409
    assert send(client, RESERVATIONS, {"qty": "1"}).status_code == 400


def limited(two_orgs, *codes: str, warehouses: list[Any]):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


ALL = [
    "inventory.stock.view", "inventory.transfer.create", "inventory.transfer.dispatch",
    "inventory.transfer.receive", "inventory.transfer.approve", "inventory.reservation.manage",
]  # fmt: skip


def test_each_end_does_only_its_own_part(two_orgs, road):
    source = limited(two_orgs, *ALL, warehouses=[road.world.warehouse.pk])
    destination = limited(two_orgs, *ALL, warehouses=[road.far.pk])
    made = send(source, URL, body(road, "4"))
    assert made.status_code == 201
    url = f"{URL}{made.json()['id']}/"
    assert destination.get(url).status_code == 200  # both ends see it
    assert send(destination, URL, body(road)).status_code == 404
    assert send(destination, f"{url}approve/").status_code == 404
    assert send(destination, f"{url}dispatch/").status_code == 404
    assert send(source, f"{url}dispatch/").status_code == 200
    assert send(source, f"{url}receive/").status_code == 404
    assert send(source, f"{url}resolve-discrepancy/", {"action": "RETURN"}).status_code == 404
    assert send(destination, f"{url}receive/", {"lines": []}).status_code == 200


def test_no_permission_is_403_and_other_scope_or_organization_is_404(two_orgs, road):
    transfer = draft(road, 2)
    url = f"{URL}{transfer.pk}/"
    viewer = limited(two_orgs, "inventory.stock.view", warehouses=[road.world.warehouse.pk])
    assert viewer.get(URL).json()["count"] == 1 and viewer.get(url).status_code == 200
    assert send(viewer, URL, body(road)).status_code == 403
    for step in ("approve", "cancel", "dispatch", "receive", "resolve-discrepancy"):
        assert send(viewer, f"{url}{step}/", {"action": "RETURN"}).status_code == 403, step
    assert send(viewer, RESERVATIONS, {}).status_code == 403
    nobody = limited(two_orgs, "masterdata.item.view", warehouses=[road.far.pk])
    assert nobody.get(URL).status_code == 403
    third = wh.create_warehouse(road.world.actor, road.world.org, {"code": "WH-C", "name_en": "Other"})
    outsider = limited(two_orgs, *ALL, warehouses=[third.pk])
    assert outsider.get(url).status_code == 404 and outsider.get(URL).json()["count"] == 0
    assert outsider.get(f"{URL}in-transit/").json() == []
    other = two_orgs.b.client
    assert other.get(url).status_code == 404 and send(other, f"{url}dispatch/").status_code == 404
    assert send(other, URL, body(road)).status_code == 404


def test_reservations_over_the_api(two_orgs, road):
    client, w = two_orgs.a.client, road.world
    data = {"location": str(w.a.pk), "item": str(w.item.pk), "qty": "3"}
    made = send(client, RESERVATIONS, data)
    assert made.status_code == 201 and made.json()["state"] == "ACTIVE"
    assert send(client, RESERVATIONS, {**data, "qty": "30"}).status_code == 422
    assert client.get(RESERVATIONS, {"state": "ACTIVE"}).json()["count"] == 1
    url = f"{RESERVATIONS}{made.json()['id']}/release/"
    outside = limited(two_orgs, *ALL, warehouses=[road.far.pk])
    assert outside.get(RESERVATIONS).json()["count"] == 0
    assert send(outside, RESERVATIONS, data).status_code == 404 and send(outside, url).status_code == 404
    assert send(two_orgs.b.client, url).status_code == 404
    assert send(client, url).json()["state"] == "RELEASED" and held(road) == (20, 0)
    assert send(client, url).status_code == 409
    transfer = draft(road, 2)
    transfers.approve(w.actor, w.org, transfer.pk)
    own = StockReservation.objects.get(source_doc_id=transfer.pk)
    assert send(client, f"{RESERVATIONS}{own.pk}/release/").status_code == 409 and held(road) == (20, 2)


def test_any_warehouse_of_the_organization_can_be_sent_to(two_orgs, road):
    keeper = limited(two_orgs, *ALL, warehouses=[road.world.warehouse.pk])
    found = keeper.get(f"{URL}destinations/").json()
    assert [x["code"] for x in found] == ["WH-A", "WH-B"]
    assert two_orgs.b.client.get(f"{URL}destinations/").json() == []
    viewer = limited(two_orgs, "inventory.stock.view", warehouses=[road.far.pk])
    assert viewer.get(f"{URL}destinations/").status_code == 403


# ---------------------------------------------------------------- audit of phase 6
def test_a_draft_again_after_a_reversal_refuses_new_lines_cleanly(road):
    """The reversed dispatch still points at the lines, so they are history."""
    w = road.world
    transfer = sent(road)
    reverse_transaction(transfer.events.get().transaction, w.actor, "not sent")
    transfer.refresh_from_db()
    line = transfers.TransferLine(item_id=w.item.pk, qty=Decimal(3), from_location_id=w.a.pk)
    with pytest.raises(InvalidState):
        transfers.update(w.actor, w.org, transfer.pk, str(transfer.version), {}, [line])
    transfers.update(w.actor, w.org, transfer.pk, str(transfer.version), {"remarks": "kept"}, None)


def test_a_reversal_locks_the_transfer_before_any_balance(road):
    """The order every transfer step uses; the other way round the two can deadlock."""
    transfer = sent(road)
    with CaptureQueriesContext(connections["default"]) as seen:
        reverse_transaction(transfer.events.get().transaction, road.world.actor, "not sent")
    locks = [q["sql"] for q in seen.captured_queries if "FOR UPDATE" in q["sql"]]
    first = lambda table: next(n for n, sql in enumerate(locks) if f'FROM "{table}"' in sql)  # noqa: E731
    assert first("inventory_stocktransfer") < first("inventory_inventorybalance")


def test_the_three_transfer_events_are_published(road, django_capture_on_commit_callbacks):
    seen: list[str] = []
    for code in ("transfer.dispatched", "transfer.received", "transfer.discrepancy"):
        events.subscribe(code, lambda code=code, **_: seen.append(code))
    with django_capture_on_commit_callbacks(execute=True):
        receive(road, sent(road), 4)
    assert seen == ["transfer.dispatched", "transfer.received", "transfer.discrepancy"]


def test_changing_and_cancelling_out_of_reach(two_orgs, road):
    transfer = draft(road, 2)
    url = f"{URL}{transfer.pk}/"
    third = wh.create_warehouse(road.world.actor, road.world.org, {"code": "WH-C", "name_en": "Other"})
    for client, expected in ((limited(two_orgs, *ALL, warehouses=[third.pk]), 404), (two_orgs.b.client, 404)):
        headers = {"Idempotency-Key": key(), "If-Match": '"1"'}
        assert client.patch(url, {"remarks": "x"}, format="json", headers=headers).status_code == expected
        assert send(client, f"{url}cancel/").status_code == expected
    bad = two_orgs.a.client.patch(
        url, {"lines": [{"qty": "1"}]}, format="json", headers={"Idempotency-Key": key(), "If-Match": '"1"'}
    )
    assert bad.status_code == 400, bad.content


# ---------------------------------------------------------------- review of phase 6
def test_a_replayed_posting_is_not_recorded_on_the_transfer_twice(road):
    """The HTTP layer can lose its claim and run the service again with the same key."""
    w = road.world
    transfer = draft(road)
    again = key()
    transfers.dispatch(w.actor, w.org, transfer.pk, again)
    line = transfer.lines.get()
    once = key()
    for _ in range(2):
        transfer, result = transfers.receive(w.actor, w.org, transfer.pk, [transfers.Part(line.pk, Decimal(3))], once)
    assert result.replayed and transfer.events.filter(kind="RECEIVE").count() == 1 and left(transfer) == 7
    short = key()
    for _ in range(2):
        transfer, _ = transfers.resolve_discrepancy(
            w.actor, w.org, transfer.pk, transfers.RETURN, [transfers.Part(line.pk, Decimal(2))], short
        )
    assert transfer.events.filter(kind="RETURN").count() == 1 and left(transfer) == 5
    assert stock(road, road.transit, "IN_TRANSIT") == 5
    verified()


def test_an_old_dispatch_key_does_not_send_a_reversed_transfer_again(road):
    w = road.world
    transfer = draft(road)
    old = key()
    _, result = transfers.dispatch(w.actor, w.org, transfer.pk, old)
    reverse_transaction(result.transaction, w.actor, "not sent")
    with pytest.raises(InvalidState):
        transfers.dispatch(w.actor, w.org, transfer.pk, old)
    transfer.refresh_from_db()
    assert transfer.state == "DRAFT" and stock(road, road.transit, "IN_TRANSIT") == 0


def test_ledger_verify_compares_reserved_with_the_reservations(road):
    w = road.world
    reservations.reserve(w.actor, w.org, [reservations.Hold(w.a.pk, w.item.pk, Decimal(5))])
    verified()
    InventoryBalance.objects.filter(organization=w.org, location=w.a, item=w.item).update(reserved=3)
    (found,) = selectors.ledger_mismatches()
    assert (found.kind, found.expected, found.on_hand) == ("RESERVED", 5, 3)


def test_a_transfer_line_remembers_how_it_was_entered(road):
    client = client_for(road.world.actor, road.world.org)
    made = client.post(
        URL,
        {
            "source_warehouse": str(road.world.warehouse.pk),
            "destination_warehouse": str(road.far.pk),
            "lines": [
                {
                    "item": str(road.world.item.pk),
                    "qty": "1",
                    "from_location": str(road.world.a.pk),
                    "identification_method": "SCAN",
                    "scanned_values": ["CODE-1"],
                }
            ],
        },
        format="json",
        headers={"Idempotency-Key": key()},
    )
    assert made.status_code == 201, made.content
    line = client.get(f"{URL}{made.json()['id']}/").json()["lines"][0]
    assert (line["identification_method"], line["scanned_values"]) == ("SCAN", ["CODE-1"])
