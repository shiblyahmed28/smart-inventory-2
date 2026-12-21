"""5.5 against the seeded demo (docs/modules/rbac.md reference scenario): what Abul, Sumi and Nazrul may see of the
stock, and that totals never count a warehouse outside their scope.

Warehouses A, B, C. Abul: Store Keeper at A. Sumi: Supervisor at A and B. Nazrul: Store In-Charge at A and C."""

from __future__ import annotations

import uuid
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command

from apps.inventory import selectors
from apps.inventory.services.posting import PostingLine, PostingRequest, post_transaction
from apps.masterdata import services as masterdata
from apps.masterdata.models import Category, Item, ItemType
from apps.warehouses.models import Location, Warehouse
from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.accounts.models import User
from core.organizations.models import Organization
from core.organizations.tests.fixtures import client_for

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def seeded(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()
    call_command("seed_demo", stdout=StringIO())


class Stock:
    """5 units of one new item in WH-A, 7 in WH-B, 11 in WH-C, each at Tk 2."""

    def __init__(self) -> None:
        self.org = Organization.objects.get(code="SPECTRUM-DEMO")
        self.admin = User.objects.get(username="orgadmin")
        kind = ItemType.objects.for_org(self.org).filter(is_active=True).first()
        category = Category.objects.for_org(self.org).filter(is_active=True, sku_prefix__gt="").first()
        assert kind is not None and category is not None
        data = {
            "name_en": "Scope test thing", "category": category.pk, "item_type": kind.pk, "tracking_mode": "BULK",
        }  # fmt: skip
        self.item: Item = masterdata.create_item(self.admin, self.org, data)
        self.statuses = {s.code: s for s in selectors.statuses(self.org)}
        self.warehouses = {w.code: w for w in Warehouse.objects.filter(organization=self.org)}
        self.places = {
            code: Location.objects.get(warehouse=w, system_type="RECEIVING") for code, w in self.warehouses.items()
        }
        self.receipts = {code: self.receive(code, qty) for code, qty in (("WH-A", 5), ("WH-B", 7), ("WH-C", 11))}

    def post(self, txn_type: str, code: str, **line):
        request = PostingRequest(
            organization=self.org, txn_type=txn_type, warehouse_id=self.warehouses[code].pk,
            lines=[PostingLine(item_id=self.item.pk, uom_id=self.item.base_uom_id, **line)],
        )  # fmt: skip
        return post_transaction(request, self.admin, str(uuid.uuid4())).transaction

    def receive(self, code: str, qty: int):
        return self.post(
            "RECEIPT", code, qty=Decimal(qty), to_location_id=self.places[code].pk,
            to_status_id=self.statuses["AVAILABLE"].pk, unit_cost=Decimal(2),
        )  # fmt: skip

    def client(self, username: str):
        return client_for(User.objects.get(username=username), self.org)


@pytest.fixture
def stock():
    return Stock()


def get(stock, username, url):
    response = stock.client(username).get(url)
    assert response.status_code == 200, response.content
    return response.json()


@pytest.mark.parametrize(
    ("username", "warehouses", "total"),
    [("abul", ["WH-A"], "5"), ("sumi", ["WH-A", "WH-B"], "12"), ("mgmt", ["WH-A", "WH-B", "WH-C"], "23")],
)
def test_enquiry_rows_and_totals_leave_out_what_is_out_of_scope(stock, username, warehouses, total):
    found = get(stock, username, f"/api/v1/stock/?item={stock.item.pk}&page_size=1")
    assert found["count"] == len(warehouses)
    assert found["totals"]["on_hand"] == found["totals"]["available"] == f"{total}.000000"
    for path in ("stock", "stock/available", "movements"):
        rows = get(stock, username, f"/api/v1/{path}/?page_size=200&item={stock.item.pk}")
        assert {r["warehouse_code"] for r in rows["results"]} == set(warehouses), path
    rows = get(stock, username, "/api/v1/transactions/?page_size=200")
    assert {r["warehouse_code"] for r in rows["results"]} == set(warehouses)


def test_abul_and_sumi_see_no_values_and_management_does(stock):
    url = f"/api/v1/stock/?item={stock.item.pk}"
    for username in ("abul", "sumi"):
        found = get(stock, username, url)
        assert found["totals"]["value"] is None and {r["value"] for r in found["results"]} == {None}
        move, *_ = get(stock, username, f"/api/v1/movements/?item={stock.item.pk}")["results"]
        assert (move["unit_cost"], move["value_delta"]) == (None, None)
    found = get(stock, "mgmt", url)
    assert found["totals"]["value"] == "46.000000"
    assert sorted(r["value"] for r in found["results"]) == ["10.000000", "14.000000", "22.000000"]


def test_what_is_in_another_warehouse_is_not_found(stock):
    abul = stock.client("abul")
    hidden = stock.receipts["WH-B"]
    item = f"/api/v1/items/{stock.item.pk}/bin-card/"
    assert abul.get(f"{item}?warehouse={stock.warehouses['WH-A'].pk}").status_code == 200
    assert abul.get(f"{item}?warehouse={stock.warehouses['WH-B'].pk}").status_code == 404
    assert abul.get(f"/api/v1/transactions/{hidden.pk}/").status_code == 404
    nothing = get(stock, "abul", f"/api/v1/stock/?warehouse={stock.warehouses['WH-B'].pk}")
    assert (nothing["count"], nothing["totals"]["on_hand"]) == (0, "0.000000")


def reverse(stock, username, txn):
    return stock.client(username).post(
        f"/api/v1/transactions/{txn.pk}/reverse/", {"reason": "wrong"}, format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )  # fmt: skip


def test_nazrul_reverses_in_his_warehouses_only(stock):
    assert reverse(stock, "nazrul", stock.receipts["WH-B"]).status_code == 404
    assert reverse(stock, "abul", stock.receipts["WH-A"]).status_code == 403  # a keeper cannot reverse
    assert reverse(stock, "nazrul", stock.receipts["WH-A"]).status_code == 201


def test_a_transaction_that_reaches_another_warehouse_needs_that_one_too(stock):
    status = stock.statuses["AVAILABLE"].pk
    dispatch = stock.post(
        "TRANSFER_DISPATCH", "WH-A", qty=Decimal(1), from_location_id=stock.places["WH-A"].pk,
        to_location_id=stock.places["WH-B"].pk, from_status_id=status, to_status_id=status,
    )  # fmt: skip
    refused = reverse(stock, "nazrul", dispatch)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "scope_too_narrow"
    seen = get(stock, "nazrul", f"/api/v1/transactions/{dispatch.pk}/")
    assert {m["warehouse_code"] for m in seen["movements"]} == {"WH-A"}
    assert seen["lines"][0]["to_location_code"] is None


def test_reference_scenario_sumi_finds_300_pens_and_nothing_of_wh_c(stock):
    """CONCEPT §59-§60: Pen 100 at WH-A, 200 at WH-B, some at WH-C; Sumi's enquiry says 300 and has no WH-C."""
    stock.item = masterdata.create_item(
        stock.admin,
        stock.org,
        {
            "name_en": "Pen",
            "category": stock.item.category_id,
            "item_type": stock.item.item_type_id,
            "tracking_mode": "BULK",
        },
    )
    for code, qty in (("WH-A", 100), ("WH-B", 200), ("WH-C", 50)):
        stock.receive(code, qty)
    found = get(stock, "sumi", f"/api/v1/stock/?item={stock.item.pk}&page_size=200")
    assert found["totals"]["on_hand"] == "300.000000"
    assert {r["warehouse_code"] for r in found["results"]} == {"WH-A", "WH-B"}
