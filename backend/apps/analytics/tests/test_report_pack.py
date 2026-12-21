"""The standard report pack (8.5): every report against one known scenario, and nothing outside the scope."""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from openpyxl import load_workbook

from apps.analytics.reports import REPORTS
from apps.analytics.reports.base import ReportQuery
from apps.inventory import report_selectors
from apps.inventory.services import transfers, units
from apps.inventory.services.documents import stock_out
from apps.inventory.services.documents.drafts import DocumentLine
from apps.inventory.services.posting import reverse_transaction
from apps.inventory.tests.world import build_world
from apps.masterdata.models import Party
from apps.masterdata.services import create_party
from apps.warehouses import services as wh
from apps.warehouses.models import ItemWarehousePolicy
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

PERMISSIONS = [
    "analytics.report.view",
    "analytics.report.export",
    "inventory.stock.view",
    "inventory.stock.view_value",
    "workflow.requisition.view",
    "workflow.custody.manage",
]


@dataclass
class Site:
    world: Any
    a: Any  # WH-A
    b: Any
    c: Any  # never in the reader's scope
    reader: Any
    milk: Any
    two_orgs: Any

    def client(self, user: Any = None) -> Any:
        return client_for(user or self.reader, self.world.org)

    def run(self, code: str, user: Any = None, **body: Any) -> dict[str, Any]:
        response = self.client(user).post(f"/api/v1/reports/{code}/data/?page_size=200", body, format="json")
        assert response.status_code == 200, (code, response.content)
        return response.json()


def table(found: dict[str, Any], *keys: str) -> list[tuple[Any, ...]]:
    return [tuple(row.get(k) for k in keys) for row in found["results"]]


@pytest.fixture
def site(two_orgs, monkeypatch, django_capture_on_commit_callbacks) -> Site:
    """A hundred days ago 40 Pens arrived in WH-A at 3.00 and 8 in WH-C. Today: Paper at 2.00, 100 into WH-A, 200 into
    WH-B, 50 into WH-C; 30 issued from WH-A, 5 damaged there, 10 sent on to WH-B (still on the road); Milk in two lots.
    """
    cache.clear()
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    places, warehouses = {}, {"WH-A": world.warehouse}
    for code in ("WH-B", "WH-C"):
        warehouses[code] = wh.create_warehouse(world.actor, world.org, {"code": code, "name_en": code})
        places[code] = wh.create_location(world.actor, warehouses[code], {"code": "S"})
    a, b, c = warehouses["WH-A"], warehouses["WH-B"], warehouses["WH-C"]

    real_now = timezone.now
    monkeypatch.setattr(timezone, "now", lambda: real_now() - timedelta(days=100))
    pen = world.other
    world.post("OPENING", world.line(40, item=pen, target=world.a, unit_cost=Decimal(3)))
    world.post("OPENING", world.line(8, item=pen, target=places["WH-C"], unit_cost=Decimal(3)), warehouse_id=c.pk)
    monkeypatch.setattr(timezone, "now", real_now)

    world.post("RECEIPT", world.line(100, target=world.a, unit_cost=Decimal(2)))
    world.post("RECEIPT", world.line(200, target=places["WH-B"], unit_cost=Decimal(2)), warehouse_id=b.pk)
    world.post("RECEIPT", world.line(50, target=places["WH-C"], unit_cost=Decimal(2)), warehouse_id=c.pk)
    ItemWarehousePolicy.objects.create(
        organization=world.org, item=world.item, warehouse=a, reorder_point=Decimal(60), created_by=world.actor,
        updated_by=world.actor,
    )  # fmt: skip
    with django_capture_on_commit_callbacks(execute=True):
        world.issue(30)
        world.post(
            "STATUS_CHANGE", world.line(5, source=world.a, target=world.a, to_status="DAMAGED"), reason_code="DAMAGE"
        )
        line = transfers.TransferLine(world.item.pk, Decimal(10), world.a.pk)
        draft = transfers.create(world.actor, world.org, a.pk, b.pk, {}, [line])
        transfers.dispatch(world.actor, world.org, draft.pk, str(uuid.uuid4()))
    milk = world.new_item("Milk", tracking_mode="LOT")
    for number, days, warehouse, place in (
        ("SOON", 10, a, world.a),
        ("LATER", 200, a, world.a),
        ("THEIRS", 3, c, places["WH-C"]),
    ):
        data = {"item": milk.pk, "lot_no": number, "expiry_date": timezone.localdate() + timedelta(days=days)}
        lot = units.create_lot(world.actor, world.org, data)
        world.post(
            "RECEIPT", world.line(4, item=milk, target=place, lot_id=lot.pk, unit_cost=Decimal(1)),
            warehouse_id=warehouse.pk,
        )  # fmt: skip
    reader = two_orgs.new_user()
    grant(reader, world.org, PERMISSIONS, "WAREHOUSES", code="SUPERVISOR", default_warehouses=[a.pk, b.pk])
    return Site(world, a, b, c, reader, milk, two_orgs)


def never_shows_wh_c(site: Site, code: str, **body: Any) -> None:
    """Shared by every warehouse report: WH-C is in no row and in no file, and asking for it is "not found"."""
    found = site.run(code, **body)
    assert "WH-C" not in str(found["results"]), code
    response = site.client().post(f"/api/v1/reports/{code}/export/", {**body, "format": "xlsx"}, format="json")
    assert response.status_code == 200, (code, response.content)
    sheet = load_workbook(io.BytesIO(response.content), read_only=True)["Report"]
    assert not any("WH-C" in str(v) for row in sheet.iter_rows(values_only=True) for v in row if v is not None), code
    asked = {**body, "filters": {**body.get("filters", {}), "warehouses": [str(site.c.pk)]}}
    assert site.client().post(f"/api/v1/reports/{code}/data/", asked, format="json").status_code == 404, code


WAREHOUSE_REPORTS = sorted(code for code, r in REPORTS.items() if r.warehouse_based)


@pytest.mark.parametrize("code", WAREHOUSE_REPORTS)
def test_a_warehouse_out_of_scope_never_appears(site, code):
    body = {"filters": {"item": str(site.world.item.pk)}} if code == "item_ledger" else {}
    never_shows_wh_c(site, code, **body)


def test_the_pack_is_complete():
    assert set(REPORTS) == {
        "stock_balance", "stock_valuation", "item_ledger", "movement_register", "receipts_register",
        "issues_register", "transfers", "low_stock", "near_expiry", "held_stock", "slow_moving", "stock_ageing",
        "opening_statement", "requisitions_outstanding", "requisitions_issued", "entitlement_usage",
        "custody_outstanding", "custody_overdue", "user_activity",
        "audit_trail",
    }  # fmt: skip
    for definition in REPORTS.values():
        assert definition.bn and all(c.bn for c in definition.columns) and "ORG_ADMIN" in definition.default_access
        assert len({c.key for c in definition.columns}) == len(definition.columns), definition.code


def test_balance_and_valuation(site):
    found = site.run("stock_valuation", filters={"search": "Paper"})
    # WH-A: 100 - 30 - 10 = 60 on the books, of them 5 damaged; WH-B: 200
    assert table(found, "warehouse", "on_hand", "unit_cost", "value") == [
        ("WH-A", "60", "2.00", "120.00"),
        ("WH-B", "210", "2.00", "420.00"),  # the 10 on the road are counted where they are going
    ]
    assert found["totals"] == {"value": "540.00"}
    combined = site.run("stock_valuation", mode="combined", filters={"search": "Paper"})
    assert table(combined, "on_hand", "value") == [("270", "540.00")]


def test_item_ledger_carries_a_running_balance(site):
    found = site.run("item_ledger", filters={"item": str(site.world.item.pk)})
    wh_a = [r for r in found["results"] if r["warehouse"] == "WH-A"]
    assert [(r["type_en"], r.get("qty_in"), r.get("qty_out"), r["balance"]) for r in wh_a] == [
        ("Opening balance", None, None, "0"),
        ("Receipt", "100", None, "100"),
        ("Issue", None, "30", "70"),
        ("Status change", "5", "5", "70"),
        ("Transfer dispatch", None, "10", "60"),
    ]  # fmt: skip
    assert [r["balance"] for r in found["results"] if r["warehouse"] == "WH-B"][-1] == "210"
    missing = site.client().post("/api/v1/reports/item_ledger/data/", {}, format="json")
    assert missing.status_code == 400
    unknown = {"filters": {"item": str(uuid.uuid4())}}
    assert site.client().post("/api/v1/reports/item_ledger/data/", unknown, format="json").status_code == 404


def test_movement_register(site):
    found = site.run("movement_register", filters={"search": "Paper"})
    wh_b = [r for r in found["results"] if r["warehouse"] == "WH-B"]
    assert table({"results": wh_b}, "type_en", "qty", "value") == [
        ("Receipt", "200", "400.00"),
        ("Transfer dispatch", "10", "20.00"),
    ]
    issued = [r for r in found["results"] if r["type_en"] == "Issue"]
    assert table({"results": issued}, "warehouse", "qty", "value") == [("WH-A", "-30", "-60.00")]
    old = {"date_from": "2020-01-01", "date_to": "2020-01-31"}
    assert site.run("movement_register", filters=old)["count"] == 0


def test_receipts_issues_and_opening_registers(site):
    receipts = site.run("receipts_register", filters={"search": "Paper"})
    assert table(receipts, "warehouse", "qty", "value") == [("WH-A", "100", "200.00"), ("WH-B", "200", "400.00")]
    assert receipts["totals"] == {"value": "600.00"}
    issues = site.run("issues_register")
    assert table(issues, "warehouse", "qty", "unit_cost", "value") == [("WH-A", "30", "2.00", "60.00")]
    assert issues["results"][0]["receiver_en"] == site.world.receiver.display_name_en
    assert issues["totals"] == {"value": "60.00"}
    opening = site.run("opening_statement")
    assert table(opening, "warehouse", "qty", "value") == [("WH-A", "40", "120.00")]


def test_transfers_show_what_is_on_the_road(site):
    found = site.run("transfers")
    assert table(found, "source", "destination", "qty", "dispatched", "received", "in_transit") == [
        ("WH-A", "WH-B", "10", "10", "0", "10")
    ]


def test_low_stock_near_expiry_and_held(site):
    low = site.run("low_stock")
    assert [(r["warehouse"], r["reorder_point"]) for r in low["results"]] == [("WH-A", "60")]
    soon = site.run("near_expiry")
    assert table(soon, "warehouse", "lot", "days_left", "qty") == [("WH-A", "SOON", 10, "4")]
    assert site.run("near_expiry", filters={"days": 365})["count"] == 2
    held = site.run("held_stock")
    assert table(held, "warehouse", "status_en", "qty", "value") == [("WH-A", "Damaged", "5", "10.00")]


def test_slow_moving_and_ageing(site):
    slow = site.run("slow_moving")
    # only the Pens have stood for longer than 90 days without being issued; the new arrivals are not "slow"
    assert [(r["warehouse"], r["on_hand"], r["idle_days"], r["value"]) for r in slow["results"]] == [
        ("WH-A", "40", None, "120.00")
    ]
    assert site.run("slow_moving", filters={"days": 200})["count"] == 0
    aged = {(r["warehouse"], r["item_name_en"]): r for r in site.run("stock_ageing")["results"]}
    pens, paper = aged[("WH-A", "Pen")], aged[("WH-A", "Paper")]
    assert (pens["age_30"], pens["age_90"], pens["age_180"], pens["age_older"]) == ("0", "0", "40", "0")
    assert (paper["on_hand"], paper["age_30"], paper["age_older"]) == ("60", "60", "0")


def test_audit_reports_need_the_audit_permission_for_the_whole_organization(site):
    nobody = site.client().get("/api/v1/reports/").json()["results"]
    assert not {"audit_trail", "user_activity"} & {r["code"] for r in nobody}
    assert site.client().post("/api/v1/reports/audit_trail/data/", {}, format="json").status_code == 403
    auditor = site.two_orgs.new_user()
    grant(auditor, site.world.org, [*PERMISSIONS, "audit.log.view"], code="ORG_ADMIN")
    activity = site.run("user_activity", auditor, filters={"search": "inventory.transaction"})
    assert activity["count"] == len({(r["person"], r["action"]) for r in activity["results"]}) > 0
    assert all("inventory.transaction" in r["action"] for r in activity["results"])
    trail = site.run("audit_trail", auditor, filters={"search": "inventory.transfer"})
    assert trail["count"] == 2 and {r["object_type"] for r in trail["results"]} == {"inventory.stocktransfer"}
    made = site.client(auditor).post("/api/v1/reports/audit_trail/export/", {"format": "pdf"}, format="json")
    assert made.status_code == 200 and made.content.startswith(b"%PDF")


def test_the_issues_register_filters_by_receiver_and_purpose(site):
    receiver = site.world.receiver

    def run(**asked: str) -> int:
        return site.run("issues_register", filters=asked)["count"]

    assert run(receiver_type=receiver.party_type) == 1
    assert run(receiver_type="CUSTOMER" if receiver.party_type != "CUSTOMER" else "OTHER") == 0
    assert run(department="no such department") == 0
    assert run(purpose="no such purpose") == 0
    bad = {"filters": {"receiver_type": "NOBODY"}}
    assert site.client().post("/api/v1/reports/issues_register/data/", bad, format="json").status_code == 400
    elsewhere = {"filters": {"purpose": "x"}}
    assert site.client().post("/api/v1/reports/receipts_register/data/", elsewhere, format="json").status_code == 400


def test_a_reversed_receipt_is_left_out_of_the_registers_and_cancels_in_the_ledger(site):
    made = site.world.receive(7).transaction
    reverse_transaction(made, site.world.actor, "wrong")
    assert made.number not in str(site.run("receipts_register")["results"])
    assert site.run("receipts_register")["totals"] == {"value": "608.00"}
    card = site.run("item_ledger", filters={"item": str(site.world.item.pk)})
    assert [r["balance"] for r in card["results"] if r["warehouse"] == "WH-A"][-1] == "60"


def test_the_receiver_filters_find_what_matches(site):
    world = site.world
    unit = create_org_unit(world.actor, world.org, {"code": "HR", "name_en": "Human Resources", "type": "DEPARTMENT"})
    data = {"party_type": "DEPARTMENT", "org_unit": unit.pk}
    receiver = Party.objects.filter(org_unit=unit).first() or create_party(world.actor, world.org, data)
    document = stock_out.create(
        world.actor, world.org, site.a.pk, {"counterparty_id": receiver.pk, "purpose": "Annual audit"},
        [DocumentLine(item_id=world.item.pk, qty=Decimal(2), location_id=world.a.pk)],
    )  # fmt: skip
    stock_out.post(world.actor, world.org, document.pk, document.etag, str(uuid.uuid4()))
    for asked in ({"department": "human"}, {"purpose": "audit"}, {"receiver_type": "DEPARTMENT"}):
        found = site.run("issues_register", filters=asked)["results"]
        assert "2" in [r["qty"] for r in found], asked
    assert site.run("issues_register", filters={"purpose": "audit"})["count"] == 1


def test_ledger_reports_are_found_by_index(site):
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL enable_seqscan = off")  # a handful of rows would always be scanned
    ids = (site.a.pk,)
    for found in (
        report_selectors.movement_register(site.world.org, ids, {}),
        report_selectors.document_lines_register(site.world.org, ids, {}, report_selectors.ISSUE),
    ):
        plan = found.queryset.explain()
        assert "Index" in plan and "Seq Scan on inventory_inventorymovement" not in plan, plan


def test_an_audit_permission_for_one_warehouse_is_not_enough(site):
    keeper = site.two_orgs.new_user()
    grant(keeper, site.world.org, [*PERMISSIONS, "audit.log.view"], "WAREHOUSES", code="ORG_ADMIN",
          default_warehouses=[site.a.pk])  # fmt: skip
    assert site.client(keeper).post("/api/v1/reports/audit_trail/data/", {}, format="json").status_code == 403


def test_another_organization_sees_none_of_it_and_a_keeper_may_only_look(site):
    stranger = site.two_orgs.b
    wh.create_warehouse(stranger.user, stranger.organization, {"code": "WH-A", "name_en": "Theirs"})
    theirs = site.two_orgs.new_user()
    grant(theirs, stranger.organization, PERMISSIONS, code="ORG_ADMIN")
    for code in WAREHOUSE_REPORTS:
        if code == "item_ledger":
            continue
        response = client_for(theirs, stranger.organization).post(f"/api/v1/reports/{code}/data/", {}, format="json")
        assert response.status_code == 200, (code, response.content)
        text = str(response.json()["results"])
        assert "Paper" not in text and site.world.item.code not in text, code
    keeper = site.two_orgs.new_user()
    grant(keeper, site.world.org, PERMISSIONS, "WAREHOUSES", code="STORE_KEEPER", default_warehouses=[site.a.pk])
    assert site.client(keeper).post("/api/v1/reports/stock_balance/data/", {}, format="json").status_code == 200
    asked = {"format": "csv"}
    export = site.client(keeper).post("/api/v1/reports/stock_balance/export/", asked, format="json")
    assert export.status_code == 403


@pytest.mark.parametrize("code", ["audit_trail", "user_activity"])
def test_the_audit_reports_read_only_the_page_asked_for(site, code):
    query = ReportQuery(site.world.org, (), {}, False)
    rows = REPORTS[code].rows(query)
    assert not isinstance(rows, list)
    with CaptureQueriesContext(connection) as made:
        assert len(rows[0:1]) == 1
    assert "LIMIT 1" in made.captured_queries[-1]["sql"]
