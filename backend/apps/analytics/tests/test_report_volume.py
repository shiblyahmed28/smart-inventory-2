"""Ledger reports at 10,000 movements (8.5): each page under two seconds, and the item's history found by index."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection

from apps.analytics.reports import REPORTS
from apps.inventory import selectors
from apps.inventory.tests.world import build_world
from core.organizations.tests.fixtures import client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.slow, pytest.mark.timing]

ITEMS, POSTINGS, LINES = 100, 50, 200  # 10,000 movements
SECONDS = 2.0


def test_every_warehouse_report_answers_quickly_on_ten_thousand_movements(two_orgs):
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    items = [world.new_item(f"Item {n:03}") for n in range(ITEMS)]
    for posting in range(POSTINGS):
        lines = [
            world.line(2, item=items[(posting + n) % ITEMS], target=world.a, unit_cost=Decimal(3)) for n in range(LINES)
        ]
        world.post("RECEIPT", *lines)
    assert selectors.movements(world.org, [world.warehouse.pk], {}).count() == POSTINGS * LINES
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")

    reader = two_orgs.new_user()
    grant(
        reader, world.org,
        ["analytics.report.view", "inventory.stock.view", "inventory.stock.view_value", "workflow.requisition.view",
         "workflow.custody.manage"],
        code="ORG_ADMIN",
    )  # fmt: skip
    client = client_for(reader, world.org)
    assert client.get("/api/v1/reports/").status_code == 200  # the first request also pays for loading the app
    took: dict[str, float] = {}
    for code, definition in REPORTS.items():
        if not definition.warehouse_based:
            continue
        body: dict[str, Any] = {"filters": {"item": str(items[0].pk)}} if code == "item_ledger" else {}
        started = time.monotonic()
        response = client.post(f"/api/v1/reports/{code}/data/", body, format="json")
        took[code] = time.monotonic() - started
        assert response.status_code == 200, (code, response.content)
    assert not {code: round(s, 2) for code, s in took.items() if s >= SECONDS}

    card = selectors.bin_card(world.org, items[0].pk, world.warehouse.pk, None, None)
    plan = card.lines.explain()
    assert "inv_mov_item_wh_time_idx" in plan, plan
