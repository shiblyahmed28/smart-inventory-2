"""The header search (8.6): a few of each kind, and never anything outside the warehouses of the one who asks."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone

from apps.inventory.services import transfers
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

CODES = ["masterdata.item.view", "inventory.stock.view", "warehouses.warehouse.view"]


@pytest.fixture
def site(two_orgs) -> Any:
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    b = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Depot"})
    shelf = wh.create_location(world.actor, b, {"code": "SHELF"})
    here = world.receive(5).transaction
    there = world.post("RECEIPT", world.line(5, target=shelf), warehouse_id=b.pk).transaction
    reader = two_orgs.new_user()
    grant(reader, world.org, CODES, "WAREHOUSES", code="STORE_KEEPER", default_warehouses=[world.warehouse.pk])
    return world, b, here, there, reader, two_orgs


def found(user: Any, world: Any, q: str) -> dict[str, list[str]]:
    response = client_for(user, world.org).get("/api/v1/search/", {"q": q})
    assert response.status_code == 200, response.content
    return {g["type"]: [x["code"] for x in g["results"]] for g in response.json()["groups"]}


def test_items_documents_and_locations_are_found_within_the_scope(site):
    world, _, here, there, reader, _ = site
    assert found(reader, world, "Pap")["items"] == [world.item.code]
    assert found(reader, world, "RCV")["documents"] == [here.number]
    assert there.number not in str(found(reader, world, there.number))
    assert "locations" not in found(reader, world, "SHELF")
    everywhere = found(world.actor, world, "RCV")["documents"]
    assert set(everywhere) == {here.number, there.number}
    assert found(world.actor, world, "SHELF")["locations"] == ["SHELF"]


def test_lots_and_units_only_of_the_warehouses_in_reach(site):
    world, b, _, _, reader, _ = site
    milk = world.new_item("Milk", tracking_mode="LOT")
    shelf = b.locations.get(code="SHELF")
    world.post("RECEIPT", world.line(2, item=milk, target=world.a, lot_id=world.lot(milk, "BATCH-HERE")))
    world.post(
        "RECEIPT", world.line(2, item=milk, target=shelf, lot_id=world.lot(milk, "BATCH-THERE")), warehouse_id=b.pk
    )
    assert found(reader, world, "BATCH")["lots"] == ["BATCH-HERE"]


def test_five_of_a_kind_at_most(site):
    world, *_, reader, _ = site
    for n in range(7):
        world.new_item(f"Widget {n}")
    assert len(found(reader, world, "Widget")["items"]) == 5


def test_each_kind_needs_its_permission(site):
    world, *_, two_orgs = site
    items_only = two_orgs.new_user()
    grant(items_only, world.org, ["masterdata.item.view"], code="REQUISITIONER")
    assert set(found(items_only, world, "Pap")) == {"items"}
    assert found(items_only, world, "RCV") == {}
    nobody = two_orgs.new_user()
    grant(nobody, world.org, ["analytics.dashboard.view"], code="APPROVER")
    assert client_for(nobody, world.org).get("/api/v1/search/", {"q": "Pap"}).status_code == 403


def test_the_term_is_checked_and_another_organization_sees_nothing(site):
    world, *_, reader, two_orgs = site
    client = client_for(reader, world.org)
    assert client.get("/api/v1/search/", {"q": "P"}).status_code == 400
    assert client.get("/api/v1/search/").status_code == 400
    theirs = two_orgs.b.client.get("/api/v1/search/", {"q": "Pap"})
    assert theirs.status_code == 200 and theirs.json() == {"groups": []}


def test_a_unit_is_found_by_its_serial_only_within_reach(site):
    world, b, _, _, reader, _ = site
    laptop = world.new_item("Laptop", tracking_mode="SERIALIZED")
    shelf = b.locations.get(code="SHELF")
    world.post("RECEIPT", world.line(1, item=laptop, target=world.a, serial_no="SRL-HERE"))
    world.post("RECEIPT", world.line(1, item=laptop, target=shelf, serial_no="SRL-THERE"), warehouse_id=b.pk)
    hits = client_for(reader, world.org).get("/api/v1/search/", {"q": "SRL-"}).json()["groups"]
    (units,) = [g for g in hits if g["type"] == "units"]
    assert len(units["results"]) == 1 and "SRL-THERE" not in str(units)


def test_matching_transfers_do_not_hide_newer_documents(site):
    world, b, *_ = site
    for _ in range(5):
        line = transfers.TransferLine(world.item.pk, Decimal(1), world.a.pk)
        transfers.create(world.actor, world.org, world.warehouse.pk, b.pk, {}, [line])
    newest = world.receive(1).transaction
    assert newest.number in found(world.actor, world, str(timezone.localdate().year))["documents"]
