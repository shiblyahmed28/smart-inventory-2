"""5.5: `/stock/`, `/stock/available/`, `/movements/`, the bin card, `/transactions/` and reversal."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone

from apps.inventory.models import InventoryBalance, InventoryTransaction
from apps.inventory.services import units
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant
from tests.isolation.harness import assert_isolated

from .world import build_world

pytestmark = pytest.mark.django_db
D = Decimal
STOCK, MOVES, TXNS = "/api/v1/stock/", "/api/v1/movements/", "/api/v1/transactions/"
VIEW, REVERSE = "inventory.stock.view", "inventory.transaction.reverse"


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


def ok(response) -> Any:
    assert response.status_code == 200, response.content
    return response.json()


def bin_card(client, world, item=None, warehouse=None, query=""):
    pk, where = (item or world.item).pk, (warehouse or world.warehouse).pk
    return ok(client.get(f"/api/v1/items/{pk}/bin-card/?warehouse={where}{query}"))


def reverse(client, txn, reason="entered twice", key=None):
    headers = {} if key == "" else {"HTTP_IDEMPOTENCY_KEY": key or str(uuid.uuid4())}
    return client.post(f"{TXNS}{txn.pk}/reverse/", {"reason": reason}, format="json", **headers)


def on_hand(world, item=None) -> Decimal:
    rows = InventoryBalance.objects.filter(organization=world.org, item=item or world.item)
    return sum((r.on_hand for r in rows), D(0))


def busy(world):
    """Receipts, a move, an issue, a status change and a reversal of one item."""
    world.post("RECEIPT", world.line(10, target=world.a, unit_cost=D(3)))
    world.post("RECEIPT", world.line(2, target=world.b, uom=world.box, unit_cost=D(48)))
    world.post("TRANSFER_DISPATCH", world.line(4, source=world.a, target=world.b))
    world.issue(5, frm=world.b)
    world.post("STATUS_CHANGE", world.line(2, source=world.a, target=world.a, to_status="DAMAGED"))
    return world.receive(7).transaction


# ---------------------------------------------------------------- bin card
def test_the_bin_card_running_balance_equals_the_balance_table(client, world):
    last = busy(world)
    assert reverse(client, last).status_code == 201
    card = bin_card(client, world)
    running = D(card["opening_balance"])
    for line in card["results"]:
        running += D(line["qty_in"]) - D(line["qty_out"])
        assert D(line["balance"]) == running
    assert running == D(card["closing_balance"]) == on_hand(world) == 29  # 10 + 24 - 5
    assert (card["count"], card["uom_code"]) == (7, "EACH")
    moved = card["results"][2]  # a move inside the warehouse: in and out, the balance unchanged
    assert (moved["qty_in"], moved["qty_out"], moved["balance"]) == ("4.000000", "4.000000", "34.000000")


def test_the_bin_card_carries_the_balance_across_pages_and_dates(client, world):
    busy(world)
    whole = bin_card(client, world)["results"]
    second = bin_card(client, world, query="&page_size=2&page=2")
    assert second["results"] == whole[2:4] and second["closing_balance"] == whole[-1]["balance"]
    today = timezone.localdate()
    later = bin_card(client, world, query=f"&date_from={today + timedelta(days=1)}")
    assert (later["opening_balance"], later["results"]) == (whole[-1]["balance"], [])
    before = bin_card(client, world, query=f"&date_to={today - timedelta(days=1)}")
    assert (before["opening_balance"], before["closing_balance"]) == ("0.000000", "0.000000")


# ---------------------------------------------------------------- enquiry
def test_stock_is_listed_and_filtered(client, world):
    pen = world.new_item("Matador Pen", tracking_mode="LOT")
    today = timezone.localdate()
    lot = units.create_lot(world.actor, world.org, {"item": pen.pk, "lot_no": "L1", "expiry_date": today})
    world.receive(10)
    world.post("RECEIPT", world.line(6, item=pen, target=world.b, lot_id=lot.pk, unit_cost=D(5)))
    everything = ok(client.get(STOCK))
    assert everything["count"] == 2 and everything["totals"]["on_hand"] == "16.000000"
    assert everything["totals"]["value"] == "30.000000"  # the first receipt had no price
    for query in (
        f"item={pen.pk}", f"lot={lot.pk}", f"location={world.b.pk}", f"expiry_to={today}", "search=matador",
    ):  # fmt: skip
        (row,) = ok(client.get(f"{STOCK}?{query}"))["results"]
        assert (row["item_code"], row["lot_no"], row["available"], row["value"]) == (
            pen.code, "L1", "6.000000", "30.000000",
        ), query  # fmt: skip
    assert ok(client.get(f"{STOCK}?category={world.category.pk}"))["count"] == 2
    assert ok(client.get(f"{STOCK}?category={uuid.uuid4()}"))["count"] == 0
    assert ok(client.get(f"{STOCK}?expiry_from={today + timedelta(days=1)}"))["count"] == 0
    assert ok(client.get(f"{STOCK}?warehouse={world.warehouse.pk}&status={world.statuses['DAMAGED'].pk}"))["count"] == 0


def test_stock_is_filtered_by_status_code(client, world):
    world.post("RECEIPT", world.line(10, target=world.a))
    world.post("STATUS_CHANGE", world.line(3, source=world.a, target=world.a, to_status="DAMAGED"))
    found = ok(client.get(f"{STOCK}?status_code=DAMAGED"))
    assert [r["status_code"] for r in found["results"]] == ["DAMAGED"]
    assert found["results"][0]["tracking_mode"] == "BULK"  # the screen offers the unit drill-down by this
    assert Decimal(found["totals"]["on_hand"]) == 3
    assert ok(client.get(f"{STOCK}?status_code=LOST"))["count"] == 0


def test_a_location_includes_what_is_below_it(client, world):
    shelf = wh.create_location(world.actor, world.warehouse, {"code": "S1", "parent": world.a.pk})
    world.receive(3, to=shelf)
    world.receive(2)
    assert ok(client.get(f"{STOCK}?location={world.a.pk}"))["totals"]["on_hand"] == "5.000000"
    assert ok(client.get(f"{STOCK}?location={shelf.pk}"))["totals"]["on_hand"] == "3.000000"


def test_the_units_of_one_place_are_one_row_and_empty_rows_are_hidden(client, world):
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    world.post("RECEIPT", *[world.line(1, item=camera, target=world.a, unit_cost=D(100)) for _ in range(3)])
    (row,) = ok(client.get(f"{STOCK}?item={camera.pk}"))["results"]
    assert (row["on_hand"], row["value"]) == ("3.000000", "300.000000")
    world.receive(1)
    world.issue(1)
    assert ok(client.get(f"{STOCK}?item={world.item.pk}"))["count"] == 0
    assert ok(client.get(f"{STOCK}?item={world.item.pk}&include_zero=true"))["count"] == 1


def test_available_leaves_out_reserved_and_what_may_not_be_issued(client, world):
    world.receive(10)
    world.post("STATUS_CHANGE", world.line(3, source=world.a, target=world.a, to_status="DAMAGED"))
    InventoryBalance.objects.filter(organization=world.org, status=world.statuses["AVAILABLE"]).update(reserved=2)
    (row,) = ok(client.get(f"{STOCK}available/?item={world.item.pk}"))["results"]
    assert (row["on_hand"], row["reserved"], row["available"]) == ("7.000000", "2.000000", "5.000000")


# ---------------------------------------------------------------- ledger and transactions
def test_the_ledger_uses_cursor_pagination(client, world):
    busy(world)
    seen, url = [], f"{MOVES}?page_size=3&ordering=qty_delta"  # ?ordering= cannot change the ledger's order
    while url:
        page = ok(client.get(url))
        assert page["count"] is None and len(page["results"]) <= 3
        seen += [row["id"] for row in page["results"]]
        url = page["next"]
        assert url is None or "cursor=" in url
    assert seen == sorted(seen, reverse=True) and len(seen) == len(set(seen)) == 8
    assert ok(client.get(TXNS))["count"] is None


def test_movements_and_transactions_are_filtered(client, world):
    last = busy(world)
    assert len(ok(client.get(f"{MOVES}?txn={last.pk}"))["results"]) == 1
    assert len(ok(client.get(f"{MOVES}?txn_type=ISSUE&warehouse={world.warehouse.pk}"))["results"]) == 1
    assert len(ok(client.get(f"{MOVES}?location={world.b.pk}&item={world.item.pk}"))["results"]) == 3
    today = timezone.localdate()
    assert ok(client.get(f"{MOVES}?date_to={today - timedelta(days=1)}"))["results"] == []
    (found,) = ok(client.get(f"{TXNS}?number={last.number}"))["results"]
    assert (found["id"], found["state"], found["warehouse_code"]) == (str(last.pk), "POSTED", "WH-A")
    detail = ok(client.get(f"{TXNS}{last.pk}/"))
    assert (len(detail["lines"]), len(detail["movements"])) == (1, 1)
    assert detail["lines"][0]["to_location_code"] == "A" and detail["movements"][0]["qty_delta"] == "7.000000"


# ---------------------------------------------------------------- reversal
def test_reversal_needs_a_key_and_replays(client, world):
    txn = world.receive(5).transaction
    assert reverse(client, txn, key="").status_code == 400
    key = str(uuid.uuid4())
    first = reverse(client, txn, key=key)
    assert first.status_code == 201, first.content
    body = first.json()
    assert (body["txn_type"], body["reverses"], body["warnings"]) == ("REVERSAL", str(txn.pk), [])
    again = reverse(client, txn, key=key)
    assert again.status_code == 201 and again.json() == body and again["Idempotent-Replayed"] == "true"
    assert reverse(client, txn, reason="other", key=key).status_code == 409
    assert on_hand(world) == 0
    assert InventoryTransaction.objects.for_org(world.org).count() == 2
    assert reverse(client, txn).json()["error"]["code"] == "invalid_state"  # twice


def test_a_reversal_that_would_go_below_zero_writes_nothing(client, world):
    txn = world.receive(5).transaction
    world.issue(3)
    counts = world.counts()
    refused = reverse(client, txn)
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "insufficient_stock"
    assert world.counts() == counts


# ---------------------------------------------------------------- input, permission, scope, organization
def test_bad_input_is_400(client, world):
    txn = world.receive(1).transaction
    card = f"/api/v1/items/{world.item.pk}/bin-card/"
    for url in (
        f"{STOCK}?item=nope", f"{STOCK}?expiry_to=soon", f"{STOCK}available/?warehouse=1", f"{MOVES}?txn_type=LOAN",
        f"{MOVES}?date_from=1/2/26", f"{TXNS}?state=OPEN", card, f"{card}?warehouse=nope",
    ):  # fmt: skip
        assert client.get(url).status_code == 400, url
    assert reverse(client, txn, reason="").status_code == 400


def test_unknown_rows_are_404(client, world):
    missing = uuid.uuid4()
    assert client.get(f"/api/v1/items/{missing}/bin-card/?warehouse={world.warehouse.pk}").status_code == 404
    assert client.get(f"/api/v1/items/{world.item.pk}/bin-card/?warehouse={missing}").status_code == 404
    assert client.get(f"{TXNS}{missing}/").status_code == 404


def test_without_the_permission_it_is_403(two_orgs, world):
    txn = world.receive(1).transaction
    nobody = two_orgs.with_permissions(two_orgs.a.organization, ["masterdata.item.view"])
    card = f"/api/v1/items/{world.item.pk}/bin-card/?warehouse={world.warehouse.pk}"
    for url in (STOCK, f"{STOCK}available/", MOVES, card, TXNS, f"{TXNS}{txn.pk}/"):
        assert nobody.get(url).status_code == 403, url
    viewer = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
    assert reverse(viewer, txn).status_code == 403


def test_another_organizations_stock_is_not_found(two_orgs, world):
    txn = world.receive(4).transaction
    other = two_orgs.b.client
    assert ok(other.get(STOCK))["count"] == 0
    assert ok(other.get(MOVES))["results"] == []
    assert ok(other.get(f"{STOCK}available/"))["count"] == 0
    assert other.get(f"/api/v1/items/{world.item.pk}/bin-card/?warehouse={world.warehouse.pk}").status_code == 404
    assert reverse(other, txn).status_code == 404

    def make(organization):
        assert organization == two_orgs.a.organization or organization == two_orgs.b.organization
        if organization == world.org:
            return txn
        return build_world(two_orgs.b.user, organization).receive(1).transaction

    assert_isolated(two_orgs, make_object=make, detail_url=lambda row: f"{TXNS}{row.pk}/", list_url=TXNS)


def test_a_warehouse_scope_limits_the_reverse_permission(two_orgs, world):
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    there = wh.create_location(world.actor, far, {"code": "IN"})
    near = world.receive(1).transaction
    distant = world.post("RECEIPT", world.line(1, target=there), warehouse_id=far.pk).transaction
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, [VIEW, REVERSE], "WAREHOUSES", default_warehouses=[world.warehouse.pk])
    limited = client_for(user, two_orgs.a.organization)
    assert reverse(limited, distant).status_code == 404
    assert reverse(limited, near).status_code == 201


def test_lost_stock_is_listed_but_not_counted_in_the_totals(client, world):
    world.post("RECEIPT", world.line(10, target=world.a, unit_cost=Decimal("5")))
    world.post("STATUS_CHANGE", world.line(4, source=world.a, target=world.a, to_status="LOST"))
    body = ok(client.get(STOCK))
    assert {r["status_code"]: r["on_hand"] for r in body["results"]} == {"AVAILABLE": "6.000000", "LOST": "4.000000"}
    assert (body["totals"]["on_hand"], body["totals"]["value"]) == ("6.000000", "30.000000")
    lost = ok(client.get(f"{STOCK}?status_code=LOST"))
    assert (lost["totals"]["on_hand"], lost["totals"]["value"]) == ("4.000000", "20.000000")
