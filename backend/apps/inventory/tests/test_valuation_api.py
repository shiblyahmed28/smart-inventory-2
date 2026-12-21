"""`/item-valuations/` (5.3): permission, warehouse scope, organization isolation, decimals as strings."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.inventory.models import ItemValuation
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant
from tests.isolation.harness import assert_isolated

from .world import build_world

pytestmark = pytest.mark.django_db
LIST = "/api/v1/item-valuations/"
CODE = "inventory.stock.view_value"


def stocked(user, organization):
    world = build_world(user, organization)
    world.post("RECEIPT", world.line(3, target=world.a, unit_cost=Decimal("2.5")))
    return world


@pytest.fixture
def world(two_orgs):
    return stocked(two_orgs.a.user, two_orgs.a.organization)


def rows(client):
    response = client.get(LIST)
    assert response.status_code == 200, response.content
    return response.json()["results"]


def test_the_list_and_one_row_with_decimals_as_strings(two_orgs, world):
    (row,) = rows(two_orgs.a.client)
    assert (row["qty"], row["value"], row["avg_cost"]) == ("3.000000", "7.500000", "2.500000")
    assert (row["method"], row["warehouse"], row["item_code"]) == ("WEIGHTED_AVERAGE", None, world.item.code)
    assert two_orgs.a.client.get(f"{LIST}{row['id']}/").json() == row


def test_without_the_permission_it_is_403(two_orgs, world):
    client = two_orgs.with_permissions(two_orgs.a.organization, ["masterdata.item.view"])
    assert client.get(LIST).status_code == 403
    pk = ItemValuation.objects.for_org(world.org).get().pk
    assert client.get(f"{LIST}{pk}/").status_code == 403


def test_it_is_read_only(two_orgs, world):
    assert two_orgs.a.client.post(LIST, {}, format="json").status_code == 405


def test_a_bad_filter_is_400(two_orgs, world):
    for query in ("item=nope", "warehouse=nope"):
        assert two_orgs.a.client.get(f"{LIST}?{query}").status_code == 400


def limited(two_orgs, warehouse):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, [CODE], "WAREHOUSES", default_warehouses=[warehouse.pk])
    return client_for(user, two_orgs.a.organization)


def test_an_organization_wide_pool_is_not_shown_to_a_warehouse_scope(two_orgs, world):
    client = limited(two_orgs, world.warehouse)
    assert rows(client) == []
    assert client.get(f"{LIST}{ItemValuation.objects.for_org(world.org).get().pk}/").status_code == 404


def test_a_warehouse_pool_follows_the_warehouse_scope(two_orgs):
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    world.use("WEIGHTED_AVERAGE", scope="WAREHOUSE")
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    there = wh.create_location(world.actor, far, {"code": "IN"})
    world.receive(1)
    world.post("RECEIPT", world.line(1, target=there), warehouse_id=far.pk)
    client = limited(two_orgs, world.warehouse)
    assert [row["warehouse_code"] for row in rows(client)] == ["WH-A"]
    hidden = ItemValuation.objects.get(warehouse=far).pk
    assert client.get(f"{LIST}{hidden}/").status_code == 404


def test_it_is_isolated_by_organization(two_orgs):
    worlds = {}

    def make(organization):
        tenant = two_orgs.a if organization == two_orgs.a.organization else two_orgs.b
        if organization.pk not in worlds:
            worlds[organization.pk] = stocked(tenant.user, organization)
        return ItemValuation.objects.for_org(organization).get()

    assert_isolated(two_orgs, make_object=make, detail_url=lambda row: f"{LIST}{row.pk}/", list_url=LIST)
