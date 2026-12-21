"""Statuses, adjustment reasons and location usage (6.4): what the document screens read."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest

from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant

from .world import build_world

pytestmark = pytest.mark.django_db
USAGE = "/api/v1/location-usage/"


@pytest.fixture
def world(two_orgs) -> Any:
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def limited(two_orgs, *codes, warehouses):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


def test_statuses_and_reasons_are_the_active_ones_of_the_organization(two_orgs, world):
    client = two_orgs.a.client
    statuses = client.get("/api/v1/inventory-statuses/").json()
    assert {x["code"] for x in statuses} >= {"AVAILABLE", "RETURNED", "SCRAP_PENDING"}
    assert {x["id"] for x in statuses} == {str(x.pk) for x in world.statuses.values()}
    reasons = client.get("/api/v1/adjustment-reasons/").json()
    assert {x["code"] for x in reasons} >= {"COUNT_CORRECTION", "THEFT"}
    nobody = limited(two_orgs, "masterdata.item.view", warehouses=[world.warehouse.pk])
    assert nobody.get("/api/v1/inventory-statuses/").status_code == 403
    assert nobody.get("/api/v1/adjustment-reasons/").status_code == 403


def test_usage_counts_the_stock_in_a_location_against_its_capacity(two_orgs, world):
    wh.update_location(world.actor, world.a, {"capacity_qty": Decimal(20), "capacity_uom": world.each.pk})
    wh.update_location(world.actor, world.b, {"capacity_weight": Decimal(50)})
    world.receive(5)
    world.receive(1, item=world.other)
    client = two_orgs.a.client
    rows = {x["location"]: x for x in client.get(USAGE, {"warehouse": str(world.warehouse.pk)}).json()}
    assert rows[str(world.a.pk)]["qty"] == {"capacity": "20.000000", "used": "6.000000", "uom_code": "EACH"}
    assert rows[str(world.b.pk)]["weight"]["used"] == "0.000000" and rows[str(world.b.pk)]["qty"] is None
    world.receive(1, to=world.b)
    rows = {x["location"]: x for x in client.get(USAGE, {"warehouse": str(world.warehouse.pk)}).json()}
    assert rows[str(world.b.pk)]["weight"]["used"] is None  # items carry no weight


def test_usage_outside_the_scope_or_organization_is_404_and_bad_input_400(two_orgs, world):
    params = {"warehouse": str(world.warehouse.pk)}
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    assert limited(two_orgs, "inventory.stock.view", warehouses=[far.pk]).get(USAGE, params).status_code == 404
    assert two_orgs.b.client.get(USAGE, params).status_code == 404
    assert two_orgs.a.client.get(USAGE, {"warehouse": str(uuid.uuid4())}).status_code == 404
    assert two_orgs.a.client.get(USAGE).status_code == 400
    assert limited(two_orgs, "masterdata.item.view", warehouses=[far.pk]).get(USAGE, params).status_code == 403
