"""`/lots/`, `/units/`, `/identifiers/` (5.4): permission, warehouse scope, organization isolation, bad input."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest

from apps.inventory.models import InventoryIdentifier, InventoryLot, InventoryUnit
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant
from tests.isolation.harness import assert_isolated

from .world import build_world

pytestmark = pytest.mark.django_db
LOTS, UNITS, IDS = "/api/v1/lots/", "/api/v1/units/", "/api/v1/identifiers/"
VIEW, RECEIVE, IDENTIFY = "inventory.stock.view", "inventory.stock_in.post", "identification.identifier.manage"


def stocked(user, organization) -> Any:
    """One lot, a camera in a case at WH-A, a camera in the far warehouse."""
    world: Any = build_world(user, organization)
    pen = world.new_item("Pen lot", tracking_mode="LOT")
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    world.pen, world.camera = pen, camera
    world.lot_id = world.lot(pen, "L-1")
    far = wh.create_warehouse(user, organization, {"code": "WH-B", "name_en": "Far"})
    there = wh.create_location(user, far, {"code": "IN"})
    world.far, world.there = far, there

    def received(target, **extra):
        line = world.line(1, item=camera, target=target, unit_cost=Decimal("99"))
        txn = world.post("RECEIPT", line, **extra).transaction
        return InventoryUnit.objects.get(pk=txn.lines.get().unit_id)

    world.case, world.inside = received(world.a), received(world.a)
    world.distant = received(there, warehouse_id=far.pk)
    return world


@pytest.fixture
def world(two_orgs):
    return stocked(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


def limited(two_orgs, world, *codes):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=[world.warehouse.pk])
    return client_for(user, two_orgs.a.organization)


def results(response):
    assert response.status_code == 200, response.content
    return response.json()["results"]


# ---------------------------------------------------------------- lots
def test_lots_are_created_read_and_changed(client, world):
    body = {"item": str(world.pen.pk), "lot_no": "L-2", "expiry_date": "2027-01-31", "attributes": {"shade": "blue"}}
    created = client.post(LOTS, body, format="json")
    assert created.status_code == 201, created.content
    url = f"{LOTS}{created.json()['id']}/"
    changed = client.patch(url, {"lot_no": "L-2b"}, format="json")
    assert changed.status_code == 200 and changed.json()["lot_no"] == "L-2b"
    assert client.get(url).json()["attributes"] == {"shade": "blue"}
    assert {x["lot_no"] for x in results(client.get(LOTS))} == {"L-1", "L-2b"}


def test_lots_are_filtered_by_expiry_date(client, world):
    for lot_no, expiry in (("E-1", "2027-01-31"), ("E-2", "2027-06-30")):
        body = {"item": str(world.pen.pk), "lot_no": lot_no, "expiry_date": expiry}
        assert client.post(LOTS, body, format="json").status_code == 201

    def found(query):
        return {x["lot_no"] for x in results(client.get(f"{LOTS}?{query}"))}

    assert found("expiry_to=2027-03-01") == {"E-1"}
    assert found("expiry_from=2027-03-01") == {"E-2"}
    assert found("expiry_from=2027-01-31&expiry_to=2027-06-30") == {"E-1", "E-2"}  # both ends count
    assert client.get(f"{LOTS}?expiry_to=soon").status_code == 400


def test_bad_lot_input(client, world):
    pen = str(world.pen.pk)
    assert client.post(LOTS, {"item": pen}, format="json").status_code == 400
    assert client.post(LOTS, {"item": str(uuid.uuid4()), "lot_no": "z"}, format="json").status_code == 404
    assert client.post(LOTS, {"item": str(world.item.pk), "lot_no": "z"}, format="json").status_code == 400
    assert client.post(LOTS, {"item": pen, "lot_no": "L-1"}, format="json").status_code == 409
    assert client.get(f"{LOTS}?item=nope").status_code == 400


# ---------------------------------------------------------------- units
def test_units_their_contents_and_history(client, world):
    url = f"{UNITS}{world.inside.pk}/"
    attached = client.post(f"{url}attach/", {"parent": str(world.case.pk)}, format="json")
    assert attached.status_code == 200, attached.content
    assert attached.json()["parent_oid"] == world.case.oid
    assert [x["oid"] for x in results(client.get(f"{UNITS}{world.case.pk}/children/"))] == [world.inside.oid]
    (moved,) = results(client.get(f"{url}history/"))
    assert (moved["txn_type"], moved["qty_delta"], moved["location_code"]) == ("RECEIPT", "1.000000", "A")
    assert "value_delta" not in moved
    detached = client.post(f"{url}detach/")
    assert detached.status_code == 200 and detached.json()["parent_unit"] is None
    assert client.post(f"{url}detach/").status_code == 409
    row = client.get(url).json()
    assert (row["in_stock"], row["location_code"], row["acquired_cost"]) == (True, "A", "99.000000")


def test_bad_unit_input(client, world):
    url = f"{UNITS}{world.inside.pk}/attach/"
    assert client.post(url, {}, format="json").status_code == 400
    assert client.post(url, {"parent": str(world.inside.pk)}, format="json").status_code == 400
    assert client.post(url, {"parent": str(uuid.uuid4())}, format="json").status_code == 404
    assert client.get(f"{UNITS}?current_warehouse=nope").status_code == 400


def test_units_and_costs_follow_the_warehouse_scope(two_orgs, world):
    client = limited(two_orgs, world, VIEW, RECEIVE)
    assert {x["oid"] for x in results(client.get(UNITS))} == {world.case.oid, world.inside.oid}
    assert client.get(f"{UNITS}{world.case.pk}/").json()["acquired_cost"] is None  # no view_value
    hidden = f"{UNITS}{world.distant.pk}/"
    for path in ("", "children/", "history/"):
        assert client.get(hidden + path).status_code == 404
    assert client.post(f"{hidden}detach/").status_code == 404
    attach = client.post(f"{hidden}attach/", {"parent": str(world.case.pk)}, format="json")
    assert attach.status_code == 404
    # nor may a hidden unit be named as the parent: "not in the same place" would reveal that it exists
    attach = client.post(f"{UNITS}{world.case.pk}/attach/", {"parent": str(world.distant.pk)}, format="json")
    assert attach.status_code == 404, attach.content


def test_history_shows_only_the_warehouses_in_scope(two_orgs, world):
    camera, unit = world.camera, world.case
    move = world.line(1, item=camera, source=world.a, target=world.there, unit_id=unit.pk)
    world.post("TRANSFER_DISPATCH", move)
    world.post(
        "TRANSFER_DISPATCH", world.line(1, item=camera, source=world.there, target=world.a, unit_id=unit.pk),
        warehouse_id=world.far.pk,
    )  # fmt: skip
    client = limited(two_orgs, world, VIEW)
    seen = results(client.get(f"{UNITS}{unit.pk}/history/"))
    assert {x["warehouse_code"] for x in seen} == {"WH-A"} and len(seen) == 3


# ---------------------------------------------------------------- identifiers
def barcode(target, value="4006381333931", kind="ITEM"):
    return {"target_type": kind, "target_id": str(target), "technology": "BARCODE", "value": value}


def test_identifiers_are_registered_and_deactivated(client, world):
    created = client.post(IDS, barcode(world.item.pk), format="json")
    assert created.status_code == 201, created.content
    url = f"{IDS}{created.json()['id']}/"
    assert client.post(IDS, barcode(world.other.pk), format="json").status_code == 409
    assert client.post(f"{url}deactivate/").json()["is_active"] is False
    assert client.post(IDS, barcode(world.other.pk), format="json").status_code == 201
    own = InventoryIdentifier.objects.get(target_id=world.case.pk)
    assert client.post(f"{IDS}{own.pk}/deactivate/").status_code == 409
    assert results(client.get(f"{IDS}?value={world.case.oid}"))[0]["target_id"] == str(world.case.pk)


def test_bad_identifier_input(client, world):
    assert client.post(IDS, {}, format="json").status_code == 400
    assert client.post(IDS, barcode(uuid.uuid4()), format="json").status_code == 404
    assert client.post(IDS, barcode(world.item.pk, value=world.case.oid[:-1] + "9"), format="json").status_code == 400
    assert client.post(IDS, {**barcode(world.item.pk), "technology": "LASER"}, format="json").status_code == 400


def test_identifiers_of_places_and_units_follow_the_warehouse_scope(two_orgs, world):
    client = limited(two_orgs, world, VIEW, IDENTIFY)
    targets = {x["target_id"] for x in results(client.get(f"{IDS}?page_size=100"))}
    assert str(world.case.pk) in targets and str(world.a.pk) in targets
    assert str(world.distant.pk) not in targets and str(world.there.pk) not in targets
    hidden = InventoryIdentifier.objects.get(target_id=world.distant.pk).pk
    assert client.get(f"{IDS}{hidden}/").status_code == 404
    assert client.post(f"{IDS}{hidden}/deactivate/").status_code == 404
    far = barcode(world.there.pk, kind="LOCATION")
    assert client.post(IDS, far, format="json").status_code == 404


# ---------------------------------------------------------------- permission and organization
def test_without_the_permission_it_is_403(two_orgs, world):
    client = two_orgs.with_permissions(two_orgs.a.organization, ["masterdata.item.view"])
    for url in (LOTS, UNITS, IDS, f"{UNITS}{world.case.pk}/history/"):
        assert client.get(url).status_code == 403, url
    viewer = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
    lot = f"{LOTS}{world.lot_id}/"
    assert viewer.post(LOTS, {}, format="json").status_code == 403
    assert viewer.patch(lot, {}, format="json").status_code == 403
    assert viewer.post(f"{UNITS}{world.case.pk}/detach/").status_code == 403
    assert viewer.post(f"{UNITS}{world.case.pk}/attach/", {}, format="json").status_code == 403
    assert viewer.post(IDS, {}, format="json").status_code == 403


@pytest.mark.parametrize(("url", "model"), [(LOTS, InventoryLot), (UNITS, InventoryUnit), (IDS, InventoryIdentifier)])
def test_they_are_isolated_by_organization(two_orgs, url, model):
    worlds = {}

    def make(organization):
        tenant = two_orgs.a if organization == two_orgs.a.organization else two_orgs.b
        if organization.pk not in worlds:
            worlds[organization.pk] = stocked(tenant.user, organization)
        return model.objects.for_org(organization).first()

    assert_isolated(two_orgs, make_object=make, detail_url=lambda row: f"{url}{row.pk}/", list_url=url)


def test_unit_and_identifier_actions_of_another_organization_are_404(two_orgs, world):
    other = two_orgs.b.client
    unit = f"{UNITS}{world.case.pk}/"
    assert other.get(f"{unit}children/").status_code == 404
    assert other.get(f"{unit}history/").status_code == 404
    assert other.post(f"{unit}attach/", {"parent": str(world.inside.pk)}, format="json").status_code == 404
    assert other.post(f"{unit}detach/").status_code == 404
    own = InventoryIdentifier.objects.get(target_id=world.case.pk)
    assert other.post(f"{IDS}{own.pk}/deactivate/").status_code == 404


def test_a_lot_with_stock_elsewhere_is_not_changed_by_a_limited_user(two_orgs, world, client):
    far_line = world.line(1, item=world.pen, target=world.there, lot_id=world.lot_id)
    world.post("RECEIPT", far_line, warehouse_id=world.far.pk)
    local = limited(two_orgs, world, VIEW, RECEIVE, IDENTIFY)
    url = f"{LOTS}{world.lot_id}/"
    refused = local.patch(url, {"expiry_date": "2030-01-31"}, format="json")
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "scope_too_narrow", refused.content
    named = local.post(IDS, barcode(world.lot_id, value="LOT-EXT-1", kind="LOT"), format="json")
    assert named.status_code == 403, named.content
    assert client.patch(url, {"expiry_date": "2030-01-31"}, format="json").status_code == 200


def test_a_lot_with_no_stock_elsewhere_stays_editable(two_orgs, world):
    local = limited(two_orgs, world, VIEW, RECEIVE)
    changed = local.patch(f"{LOTS}{world.lot_id}/", {"expiry_date": "2030-01-31"}, format="json")
    assert changed.status_code == 200, changed.content


@pytest.mark.parametrize("kind", ["UNIT", "LOCATION"])
def test_the_internal_barcode_stays_primary(client, world, kind):
    target = world.case.pk if kind == "UNIT" else world.a.pk
    asked = barcode(target, value="EXT-77", kind=kind)
    refused = client.post(IDS, {**asked, "is_primary": True}, format="json")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "internal_is_primary", refused.content
    assert InventoryIdentifier.objects.get(target_id=target, is_internal=True).is_primary
    assert not InventoryIdentifier.objects.filter(value="EXT-77").exists()
    added = client.post(IDS, asked, format="json")  # as an extra identifier it is welcome
    assert added.status_code == 201 and added.json()["is_primary"] is False, added.content
