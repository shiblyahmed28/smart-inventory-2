"""Opening stock (6.1): the once-per-item-and-warehouse rule, costs, lots, replay, reversal, and `POST /opening-stock/`
with its permission, warehouse scope, organization isolation and bad input."""

from __future__ import annotations

import uuid
from decimal import Decimal
from io import StringIO
from typing import Any

import pytest
from django.core.management import call_command

from apps.inventory import selectors
from apps.inventory.models import InventoryLot, InventoryTransaction, InventoryUnit
from apps.inventory.services.documents import opening
from apps.inventory.services.posting import reverse_transaction
from apps.warehouses import services as wh
from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.common.exceptions import ApiError
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry import services as settings_services

from .world import build_world

pytestmark = pytest.mark.django_db
URL = "/api/v1/opening-stock/"


@pytest.fixture
def world(two_orgs) -> Any:
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


def line(world, qty: Any = 5, **extra: Any) -> opening.OpeningLine:
    values = {"item_id": world.item.pk, "location_id": world.a.pk, "qty": Decimal(qty), "unit_cost": Decimal("10")}
    return opening.OpeningLine(**{**values, **extra})


def post(world, *lines: opening.OpeningLine, key: str | None = None) -> Any:
    lines = lines or (line(world),)
    return opening.post_opening(world.actor, world.org, world.warehouse.pk, lines, key or str(uuid.uuid4()))


def refused(code: str, call) -> ApiError:
    with pytest.raises(ApiError) as raised:
        call()
    assert raised.value.code == code or any(d["code"] == code for d in raised.value.details), raised.value.details
    return raised.value


def body(world, **extra: Any) -> dict[str, Any]:
    row = {"item": str(world.item.pk), "location": str(world.a.pk), "qty": "5", "unit_cost": "10", **extra}
    return {"warehouse": str(world.warehouse.pk), "lines": [row]}


def send(client, data, key: str | None = None):
    return client.post(URL, data, format="json", headers={"Idempotency-Key": key or str(uuid.uuid4())})


# ---------------------------------------------------------------- service
def test_an_opening_adds_stock_and_is_a_numbered_transaction(world):
    txn = post(world).transaction
    assert txn.txn_type == "OPENING" and txn.number.startswith("OPN-") and txn.total_value == 50
    assert world.on_hand() == 5 and selectors.ledger_mismatches() == []


def test_a_second_opening_of_an_item_in_a_warehouse_is_refused_and_writes_nothing(world):
    post(world)
    before = world.counts()
    error = refused("already_opened", lambda: post(world, line(world, item_id=world.other.pk), line(world)))
    assert [d["field"] for d in error.details] == ["lines[1].item"]
    assert world.counts() == before


def test_another_warehouse_and_several_lines_of_one_item_are_fine(world):
    post(world, line(world), line(world, location_id=world.b.pk))
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    there = wh.create_location(world.actor, far, {"code": "IN"})
    lines = (line(world, location_id=there.pk),)
    opening.post_opening(world.actor, world.org, far.pk, lines, str(uuid.uuid4()))
    assert world.on_hand(there) == 5


@pytest.mark.parametrize("warehouse_level", [False, True])
def test_the_setting_allows_another_opening(world, warehouse_level):
    post(world)
    extra = {"warehouse_id": world.warehouse.pk} if warehouse_level else {}
    settings_services.set_value(
        world.actor, "inventory.allow_additional_opening", True, organization=world.org, **extra
    )
    post(world)
    assert world.on_hand() == 10


def test_a_reversed_opening_no_longer_counts(world):
    txn = post(world).transaction
    reverse_transaction(txn, world.actor, "wrong file")
    assert world.on_hand() == 0
    post(world)
    assert world.on_hand() == 5 and selectors.ledger_mismatches() == []


def test_reversing_an_opening_whose_stock_has_left_writes_nothing(world):
    txn = post(world).transaction
    world.issue(3)
    before = world.counts()
    refused("insufficient_stock", lambda: reverse_transaction(txn, world.actor, "late"))
    assert world.counts() == before and world.on_hand() == 2


def test_the_same_key_replays_and_another_request_with_it_conflicts(world):
    key = str(uuid.uuid4())
    pen = world.new_item("Pen lot", tracking_mode="LOT")
    wanted = line(world, item_id=pen.pk, lot_no="L-9")
    first, again = post(world, wanted, key=key), post(world, wanted, key=key)
    assert again.replayed and again.transaction.pk == first.transaction.pk
    assert world.on_hand(item=pen) == 5 and InventoryLot.objects.filter(item=pen).count() == 1
    refused("idempotency_conflict", lambda: post(world, line(world), key=key))


def test_a_cost_is_needed_only_without_a_standard_cost(world):
    refused("cost_required", lambda: post(world, line(world, unit_cost=None)))
    priced = world.new_item("Priced", standard_cost="4")
    assert post(world, line(world, item_id=priced.pk, unit_cost=None)).transaction.total_value == 20
    assert post(world, line(world, unit_cost=Decimal(0))).transaction.total_value == 0


def test_lots_and_units_are_captured(world):
    pen = world.new_item("Pen lot", tracking_mode="LOT")
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    dated = line(world, item_id=pen.pk, lot_no="L-1", expiry_date=__import__("datetime").date(2030, 1, 31))
    post(world, dated, line(world, 1, item_id=camera.pk, serial_no="SN-1"))
    lot = InventoryLot.objects.get(item=pen)
    assert str(lot.expiry_date) == "2030-01-31"
    unit = InventoryUnit.objects.get(item=camera)
    assert unit.serial_no == "SN-1" and unit.current_location_id == world.a.pk and unit.oid


def test_a_refused_posting_leaves_no_lot_behind(world):
    pen = world.new_item("Pen lot", tracking_mode="LOT")
    bad = line(world, "-1", item_id=pen.pk, lot_no="L-1")
    with pytest.raises(ApiError):
        post(world, bad)
    assert not InventoryLot.objects.filter(item=pen).exists()


def test_another_date_for_an_existing_lot_is_refused(world):
    pen = world.new_item("Pen lot", tracking_mode="LOT")
    world.lot(pen, "L-1")
    day = __import__("datetime").date(2030, 1, 31)
    refused("lot_date_differs", lambda: post(world, line(world, item_id=pen.pk, lot_no="L-1", expiry_date=day)))


# ---------------------------------------------------------------- API
def test_the_api_posts_once_and_replays(client, world):
    key = str(uuid.uuid4())
    first = send(client, body(world), key)
    assert first.status_code == 201, first.content
    assert first.json()["txn_type"] == "OPENING" and first.json()["lines"][0]["qty"].startswith("5")
    again = send(client, body(world), key)
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert InventoryTransaction.objects.filter(txn_type="OPENING").count() == 1
    assert send(client, body(world, qty="6"), key).status_code == 409
    second = send(client, body(world))
    assert second.status_code == 422 and second.json()["error"]["code"] == "already_opened", second.content


def test_bad_input_is_400_and_writes_nothing(client, world):
    for data in (
        {},
        {"warehouse": str(world.warehouse.pk), "lines": []},
        body(world, qty="abc"),
        body(world, qty="0"),
        body(world, unit_cost=None),
    ):
        assert send(client, data).status_code == 400, data
    assert client.post(URL, body(world), format="json").status_code == 400  # no Idempotency-Key
    assert not InventoryTransaction.objects.exists()


def limited(two_orgs, *codes, warehouses):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


def test_without_the_permission_it_is_403(two_orgs, world):
    other = limited(two_orgs, "inventory.stock.view", warehouses=[world.warehouse.pk])
    assert send(other, body(world)).status_code == 403


def test_a_warehouse_outside_the_scope_is_404(two_orgs, world):
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    there = wh.create_location(world.actor, far, {"code": "IN"})
    local = limited(two_orgs, opening.PERMISSION, warehouses=[world.warehouse.pk])
    elsewhere = {**body(world, location=str(there.pk)), "warehouse": str(far.pk)}
    assert send(local, elsewhere).status_code == 404
    assert send(local, body(world, location=str(there.pk))).status_code == 400  # a place of another warehouse
    assert send(local, body(world)).status_code == 201


def test_another_organizations_things_are_404(two_orgs, world):
    theirs = build_world(two_orgs.b.user, two_orgs.b.organization)
    for data in (
        body(theirs),
        body(world, item=str(theirs.item.pk)),
        body(world, location=str(theirs.a.pk)),
    ):
        assert send(two_orgs.a.client, data).status_code == 404, data
    assert not InventoryTransaction.objects.exists()


def test_demo_opening_stock_is_posted_only_on_request_and_once(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()
    out = StringIO()
    call_command("seed_demo", stdout=out)
    assert not InventoryTransaction.objects.exists()
    call_command("seed_demo", "--only", "opening_stock", stdout=out)
    call_command("seed_demo", "--only", "opening_stock", stdout=out)
    assert InventoryTransaction.objects.filter(txn_type="OPENING").count() == 1
    assert selectors.ledger_mismatches() == []
