"""Widget numbers (8.1): right, scoped and cached per scope."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.analytics import widgets
from apps.analytics.services import data
from apps.inventory.services import units
from apps.inventory.services.posting import reverse_transaction
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

VIEW, MANAGEMENT = "analytics.dashboard.view", "analytics.dashboard.management_view"
STOCK, VALUE = "inventory.stock.view", "inventory.stock.view_value"


def url(code: str) -> str:
    return f"/api/v1/dashboard-widgets/{code}/data/"


@dataclass
class Site:
    world: Any
    b: Any
    c: Any
    sumi: Any  # sees WH-A and WH-B, no values


@pytest.fixture
def site(two_orgs) -> Site:
    cache.clear()
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    places = {}
    for code, qty in (("WH-B", 200), ("WH-C", 50)):
        warehouse = wh.create_warehouse(world.actor, world.org, {"code": code, "name_en": code})
        place = wh.create_location(world.actor, warehouse, {"code": "S"})
        world.post("RECEIPT", world.line(qty, target=place, unit_cost=Decimal(2)), warehouse_id=warehouse.pk)
        places[code] = warehouse
    world.post("RECEIPT", world.line(100, target=world.a, unit_cost=Decimal(2)))
    sumi = two_orgs.new_user()
    grant(sumi, world.org, [VIEW, STOCK], "WAREHOUSES", default_warehouses=[world.warehouse.pk, places["WH-B"].pk])
    return Site(world, places["WH-B"], places["WH-C"], sumi)


def ask(site: Site, user: Any, code: str, **query: Any) -> Any:
    return client_for(user, site.world.org).get(url(code), query)


def number(site: Site, user: Any, code: str, **query: Any) -> Any:
    response = ask(site, user, code, **query)
    assert response.status_code == 200, response.content
    return response.json()["data"]["value"]


def test_sumis_kpis_are_wh_a_and_wh_b_without_wh_c(site):
    assert number(site, site.sumi, "warehouses") == 2
    assert number(site, site.sumi, "items_in_stock") == 1
    assert number(site, site.sumi, "receipts_today") == 2
    by_warehouse = ask(site, site.sumi, "stock_by_warehouse").json()["data"]["rows"]
    assert [x["code"] for x in by_warehouse] == ["WH-A", "WH-B"]
    assert by_warehouse[0]["value"] is None
    boss = site.world.actor
    assert number(site, boss, "warehouses") == 3 and number(site, boss, "stock_value") == "700.00"


def test_values_are_hidden_when_one_warehouse_of_the_sum_is_not_priced(two_orgs, site):
    viewer = two_orgs.new_user()
    grant(viewer, site.world.org, [MANAGEMENT, STOCK], "ORGANIZATION")
    grant(viewer, site.world.org, [VALUE], "WAREHOUSES", default_warehouses=[site.world.warehouse.pk])
    assert number(site, viewer, "stock_value") is None
    assert number(site, viewer, "stock_value", warehouse=str(site.world.warehouse.pk)) == "200.00"


def test_management_widgets_need_the_management_permission(site):
    assert ask(site, site.sumi, "stock_value").status_code == 403
    assert ask(site, site.sumi, "abc_split").status_code == 403


def test_a_warehouse_out_of_scope_or_of_another_organization_is_not_found(two_orgs, site):
    assert ask(site, site.sumi, "items_in_stock", warehouse=str(site.c.pk)).status_code == 404
    theirs = build_world(two_orgs.b.user, two_orgs.b.organization)
    assert ask(site, site.sumi, "items_in_stock", warehouse=str(theirs.warehouse.pk)).status_code == 404
    assert ask(site, site.sumi, "items_in_stock", category=str(theirs.category.pk)).status_code == 404
    assert ask(site, site.sumi, "no_such_widget").status_code == 404
    assert two_orgs.b.client.get(url("items_in_stock"), {"warehouse": str(site.b.pk)}).status_code == 404


def test_bad_filters_are_refused(two_orgs, site):
    assert ask(site, site.sumi, "items_in_stock", warehouse="x").status_code == 400
    assert (
        ask(site, site.sumi, "receipts_issues_trend", date_from="2026-02-01", date_to="2026-01-01").status_code == 400
    )
    assert two_orgs.nobody(site.world.org).get(url("items_in_stock")).status_code == 403


def test_the_cache_key_follows_the_scope(site):
    widget = widgets.WIDGETS["items_in_stock"]
    boss = data.context(site.world.actor, site.world.org, widget, {})
    sumi = data.context(site.sumi, site.world.org, widget, {})
    assert data.cache_key(widget.code, sumi) != data.cache_key(widget.code, boss)
    grant(site.sumi, site.world.org, [VIEW, STOCK], "WAREHOUSES", default_warehouses=[site.c.pk])
    wider = data.context(site.sumi, site.world.org, widget, {})
    assert data.cache_key(widget.code, wider) != data.cache_key(widget.code, sumi)
    assert set(wider.warehouse_ids) == set(boss.warehouse_ids)


def test_the_numbers_are_kept_for_a_minute(site):
    assert number(site, site.sumi, "receipts_today") == 2
    site.world.receive(1)
    assert number(site, site.sumi, "receipts_today") == 2
    cache.clear()
    assert number(site, site.sumi, "receipts_today") == 3


def test_every_widget_answers_with_real_stock(site):
    world = site.world
    world.post("RECEIPT", world.line(10, target=world.a, unit_cost=Decimal(3)))
    world.issue(4)
    for code in widgets.WIDGETS:
        response = ask(site, world.actor, code)
        assert response.status_code == 200, (code, response.content)
    cache.clear()
    trend = ask(site, world.actor, "receipts_issues_trend").json()["data"]
    assert trend["bucket"] == "day" and len(trend["points"]) == 30
    assert trend["points"][-1] == {"date": timezone.localdate().isoformat(), "receipts": 4, "issues": 1}
    worth = ask(site, world.actor, "value_trend").json()["data"]["points"][-1]
    assert Decimal(worth["receipts"]) == 730 and Decimal(worth["issues"]) > 0
    (top,) = ask(site, world.actor, "top_issued_items").json()["data"]["rows"]
    assert (top["qty"], top["lines"]) == ("4", 1)
    split = ask(site, world.actor, "abc_split").json()["data"]["rows"]
    assert [(x["class"], x["items"]) for x in split] == [("A", 1), ("B", 0), ("C", 0)]
    (category,) = ask(site, world.actor, "stock_by_category").json()["data"]["rows"]
    assert category["code"] == "CAT" and category["items"] == 1
    assert ask(site, world.actor, "recent_activity").json()["data"]["rows"][0]["type"] == "ISSUE"
    long = ask(site, world.actor, "receipts_issues_trend", date_from=str(timezone.localdate() - timedelta(days=200)))
    assert long.json()["data"]["bucket"] == "month"


def test_a_reversed_receipt_counts_nowhere(site):
    made = site.world.receive(7)
    reverse_transaction(made.transaction, site.world.actor, "wrong")
    assert number(site, site.world.actor, "receipts_today") == 3
    trend = ask(site, site.world.actor, "receipts_issues_trend").json()["data"]["points"]
    assert trend[-1]["receipts"] == 3 and trend[-1]["issues"] == 0


def test_low_and_expiring_and_held_back_are_counted(site, django_capture_on_commit_callbacks):
    world = site.world
    wh.create_item_policy(world.actor, world.warehouse, {"item": world.item.pk, "reorder_point": Decimal(500)})
    with django_capture_on_commit_callbacks(execute=True):
        world.issue(1)
    milk = world.new_item("Milk", tracking_mode="LOT")
    soon = timezone.localdate() + timedelta(days=3)
    lot = units.create_lot(world.actor, world.org, {"item": milk.pk, "lot_no": "L1", "expiry_date": soon}).pk
    world.post("RECEIPT", world.line(3, item=milk, target=world.a, lot_id=lot))
    world.post("RECEIPT", world.line(2, item=world.other, target=world.a, to_status="DAMAGED"))
    cache.clear()
    assert number(site, world.actor, "held_back") == 1
    assert number(site, world.actor, "near_expiry") == 1
    assert number(site, world.actor, "low_stock_count") == 1
    assert number(site, world.actor, "critical_count") == 0
    (row,) = ask(site, world.actor, "low_stock").json()["data"]["rows"]
    assert (row["available"], row["reorder_point"], row["warehouse"]) == ("99", "500", "WH-A")
