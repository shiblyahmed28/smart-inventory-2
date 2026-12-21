"""Dashboard list and saved layouts (8.1)."""

from __future__ import annotations

from typing import Any

import pytest

from apps.analytics import widgets
from apps.inventory.tests.world import build_world
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

LIST = "/api/v1/dashboards/"
MINE = f"{LIST}operational/layout/"
ROLE = f"{LIST}operational/role-layout/"
VIEW, STOCK = "analytics.dashboard.view", "inventory.stock.view"


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def placed(code: str, x: int = 0, **extra: Any) -> dict[str, Any]:
    return {"code": code, "x": x, "y": 0, "w": 3, "h": 2, **extra}


def shown(client: Any, code: str = "operational") -> dict[str, Any]:
    return next(x for x in client.get(LIST).json()["results"] if x["code"] == code)


def test_each_person_sees_the_dashboards_of_their_permissions(two_orgs, world):
    user = two_orgs.new_user()
    grant(user, world.org, [VIEW, STOCK])
    assert [x["code"] for x in client_for(user, world.org).get(LIST).json()["results"]] == ["operational"]
    assert [x["code"] for x in two_orgs.a.client.get(LIST).json()["results"]] == ["operational", "management"]
    other = two_orgs.new_user()
    grant(other, world.org, [STOCK])
    assert client_for(other, world.org).get(LIST).status_code == 403


def test_the_built_in_layout_fits_twelve_columns():
    for dashboard in widgets.DASHBOARDS.values():
        layout = widgets.default_layout(dashboard)
        assert [x["code"] for x in layout] == list(dashboard.widgets)
        assert all(x["x"] + x["w"] <= 12 for x in layout)
        rows = {x["y"] for x in layout}
        assert all(sum(x["w"] for x in layout if x["y"] == y) == 12 for y in rows)


def test_a_saved_layout_is_mine_and_can_be_reset(two_orgs, world):
    client = two_orgs.a.client
    body = {"layout": [placed("low_stock_count", hidden=True)], "filters": {"days": 7}}
    assert client.patch(MINE, body, format="json").status_code == 204
    found = shown(client)
    assert found["layout_source"] == "user" and found["filters"] == {"days": 7}
    first, *rest = found["layout"]
    assert first["code"] == "low_stock_count" and first["hidden"] is True
    assert {x["code"] for x in rest} | {"low_stock_count"} == set(widgets.DASHBOARDS["operational"].widgets)
    user = two_orgs.new_user()
    grant(user, world.org, [VIEW, STOCK])
    assert shown(client_for(user, world.org))["layout_source"] == "default"
    assert client.delete(MINE).status_code == 204
    assert shown(client)["layout_source"] == "default"


def test_a_saved_warehouse_that_was_taken_away_is_dropped(two_orgs, world):
    user = two_orgs.new_user()
    grant(user, world.org, [VIEW])
    client = client_for(user, world.org)
    body = {"layout": [], "filters": {"warehouses": [str(world.warehouse.pk)]}}
    assert client.patch(MINE, body, format="json").status_code == 204
    assert shown(client)["filters"] == {"warehouses": []}


def test_the_default_of_a_role_reaches_its_holders(two_orgs, world):
    user = two_orgs.new_user()
    role = grant(user, world.org, [VIEW, STOCK]).role
    body = {"role": str(role.pk), "layout": [placed("in_transit")]}
    assert two_orgs.a.client.patch(ROLE, body, format="json").status_code == 204
    found = shown(client_for(user, world.org))
    assert found["layout_source"] == "role" and found["layout"][0]["code"] == "in_transit"
    assert two_orgs.b.client.patch(ROLE, body, format="json").status_code == 404
    assert client_for(user, world.org).patch(ROLE, body, format="json").status_code == 403


def test_bad_layouts_and_unknown_dashboards_are_refused(two_orgs, world):
    client = two_orgs.a.client
    for bad in ([placed("stock_value")], [placed("in_transit"), placed("in_transit")], [placed("in_transit", x=11)]):
        assert client.patch(MINE, {"layout": bad}, format="json").status_code == 400
    assert client.patch(MINE, {}, format="json").status_code == 400
    assert client.patch(f"{LIST}nothing/layout/", {"layout": []}, format="json").status_code == 404
    user = two_orgs.new_user()
    grant(user, world.org, [VIEW])
    managing = f"{LIST}management/layout/"
    assert client_for(user, world.org).patch(managing, {"layout": []}, format="json").status_code == 403


def test_the_list_names_the_warehouses_the_widgets_count(two_orgs, world):
    assert [x["code"] for x in shown(two_orgs.a.client)["warehouses"]] == ["WH-A"]
    user = two_orgs.new_user()
    grant(user, world.org, [VIEW])  # no sight of stock: nothing to filter by
    assert shown(client_for(user, world.org))["warehouses"] == []


def test_a_resized_and_moved_card_is_kept(two_orgs, world):
    client = two_orgs.a.client
    body = {"layout": [placed("low_stock_count", x=6, w=6, h=4)]}
    assert client.patch(MINE, body, format="json").status_code == 204
    card, *_ = shown(client)["layout"]
    assert (card["code"], card["x"], card["w"], card["h"]) == ("low_stock_count", 6, 6, 4)
