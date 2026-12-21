"""CR-101 over the API: the pool and grade masters, an item's pool list, the pool-move document and the filters."""

from __future__ import annotations

import uuid

import pytest

from apps.inventory.models import StockGrade, StockPool
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant

from .world import build_world

pytestmark = pytest.mark.django_db
POOLS, GRADES, MOVES = "/api/v1/stock-pools/", "/api/v1/stock-grades/", "/api/v1/pool-moves/"


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


def limited(two_orgs, *codes, warehouses):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


def add_pool(client, code="petty"):
    return client.post(POOLS, {"code": code, "name_en": "Petty"}, format="json")


def key():
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


@pytest.mark.parametrize("url", [POOLS, GRADES])
def test_every_organization_has_one_default(client, world, url):
    (row,) = client.get(url).json()["results"]
    assert row["is_default"] and row["is_active"]
    refused = client.delete(f"{url}{row['id']}/")
    assert refused.status_code == 400, refused.content


def test_a_pool_is_created_changed_retired_and_restored(client, world):
    made = add_pool(client)
    assert made.status_code == 201, made.content
    pk = made.json()["id"]
    assert made.json()["code"] == "PETTY"
    assert add_pool(client, "PETTY").status_code == 409
    changed = client.patch(f"{POOLS}{pk}/", {"name_en": "Petty works"}, format="json")
    assert changed.json()["name_en"] == "Petty works"
    assert client.delete(f"{POOLS}{pk}/").json()["is_active"] is False
    assert client.post(f"{POOLS}{pk}/reactivate/", {}, format="json").json()["is_active"] is True
    assert client.post(POOLS, {"code": "", "name_en": "x"}, format="json").status_code == 400


def test_masters_need_the_permission_and_stay_in_the_organization(two_orgs, world, client):
    pk = add_pool(client).json()["id"]
    viewer = limited(two_orgs, "inventory.stock.view", warehouses=[world.warehouse.pk])
    assert viewer.get(POOLS).status_code == 200
    assert add_pool(viewer, "X").status_code == 403
    assert viewer.patch(f"{POOLS}{pk}/", {"name_en": "no"}, format="json").status_code == 403
    assert two_orgs.b.client.get(f"{POOLS}{pk}/").status_code == 404
    assert two_orgs.b.client.patch(f"{POOLS}{pk}/", {"name_en": "no"}, format="json").status_code == 404


def test_an_item_pool_list_is_set_and_read(two_orgs, world, client):
    pk = add_pool(client).json()["id"]
    url = f"/api/v1/items/{world.item.pk}/pools/"
    assert client.get(url).json() == {"pools": []}
    assert client.put(url, {"pools": [pk]}, format="json").json() == {"pools": [pk]}
    assert client.put(url, {"pools": [str(uuid.uuid4())]}, format="json").status_code == 404
    assert two_orgs.b.client.get(url).status_code == 404
    viewer = limited(two_orgs, "inventory.stock.view", warehouses=[world.warehouse.pk])
    assert viewer.put(url, {"pools": []}, format="json").status_code == 403


def pool_move(client, world, pool, qty="2"):
    body = {
        "warehouse": str(world.warehouse.pk),
        "lines": [{"item": str(world.item.pk), "qty": qty, "location": str(world.a.pk), "to_pool": pool}],
    }
    return client.post(MOVES, body, format="json", **key())


def test_a_pool_move_is_written_posted_and_filtered(two_orgs, world, client):
    pool = add_pool(client).json()["id"]
    world.receive(5)
    draft = pool_move(client, world, pool)
    assert draft.status_code == 201, draft.content
    posted = client.post(f"{MOVES}{draft.json()['id']}/post/", {}, format="json", HTTP_IF_MATCH=draft["ETag"], **key())
    assert posted.status_code == 200, posted.content
    assert posted.json()["lines"][0]["to_pool_code"] == "PETTY"
    rows = client.get("/api/v1/stock/", {"pool": pool}).json()["results"]
    assert [(r["pool_code"], r["on_hand"]) for r in rows] == [("PETTY", "2.000000")]
    moves = client.get("/api/v1/movements/", {"pool": pool}).json()["results"]
    assert [m["qty_delta"] for m in moves] == ["2.000000"]


def test_a_pool_move_needs_the_permission_and_the_warehouse(two_orgs, world, client):
    pool = add_pool(client).json()["id"]
    world.receive(5)
    viewer = limited(two_orgs, "inventory.stock.view", warehouses=[world.warehouse.pk])
    assert pool_move(viewer, world, pool).status_code == 403
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    elsewhere = limited(two_orgs, "inventory.stock.view", "inventory.pool.move", warehouses=[far.pk])
    assert pool_move(elsewhere, world, pool).status_code == 404
    assert StockPool.objects.for_org(world.org).count() == 2
    assert StockGrade.objects.for_org(world.org).count() == 1
