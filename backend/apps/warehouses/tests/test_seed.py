"""The demo warehouses (4.2): idempotent, trees as described, assignments filled in, and the reset works."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command

from apps.warehouses.models import ItemWarehousePolicy, Location, Warehouse
from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.accounts.models import User
from core.rbac import selectors
from core.rbac.models import RoleAssignment

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()


def seed(*args):
    out = StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


def counts():
    return (
        Warehouse.objects.count(),
        Location.objects.count(),
        ItemWarehousePolicy.objects.count(),
        RoleAssignment.objects.count(),
    )


def test_the_three_warehouses_their_units_and_trees():
    seed()
    by_code = {w.code: w for w in Warehouse.objects.select_related("org_unit")}
    assert {c: w.org_unit.code for c, w in by_code.items() if w.org_unit} == {"WH-A": "HO", "WH-B": "CTG", "WH-C": "HO"}
    assert by_code["WH-A"].name_en == "Central Store" and by_code["WH-B"].name_en == "Chattogram Depot"
    assert by_code["WH-C"].name_en == "Sylhet Site"
    own = {c: Location.objects.filter(warehouse=w, system_type="").count() for c, w in by_code.items()}
    assert own == {"WH-A": 2 * (1 + 2 + 6 + 18), "WH-B": 1 + 1 + 2 + 4, "WH-C": 1 + 1 + 1 + 2}
    assert all(w.locations.filter(system_type__gt="").count() == 4 for w in by_code.values())


def test_the_assignments_carry_the_warehouse_lists_of_the_manual():
    seed()
    expected = {
        "abul": {"WH-A"}, "moinal": {"WH-A"}, "hossain": {"WH-B"}, "kamrul": {"WH-B"}, "sumi": {"WH-A", "WH-B"},
        "guard": {"WH-A"},
    }  # fmt: skip
    codes = {w.pk: w.code for w in Warehouse.objects.all()}
    for username, wanted in expected.items():
        assignment = RoleAssignment.objects.get(user__username=username, is_active=True)
        assert {codes[i] for i in selectors.assignment_warehouse_ids(assignment)} == wanted, username
    nazrul = RoleAssignment.objects.get(user__username="nazrul", is_active=True)
    assert nazrul.scope_mode == "ORG_UNIT" and nazrul.org_unit and nazrul.org_unit.code == "HO"
    assert User.objects.get(username="nazrul")


def test_item_policies_are_seeded_for_the_central_store():
    seed()
    policies = ItemWarehousePolicy.objects.select_related("warehouse", "default_location")
    assert policies.count() == 6 and {p.warehouse.code for p in policies} == {"WH-A"}
    for policy in policies:
        assert policy.default_location is not None and policy.default_location.full_code == "A-01-R1-S1"
        assert policy.min_qty is not None and policy.max_qty is not None and policy.min_qty < policy.max_qty


def test_seeding_twice_changes_nothing():
    seed()
    first = counts()
    seed()
    assert counts() == first


def test_an_assignment_seeded_before_the_warehouses_got_its_list_later():
    seed("--only", "accounts")
    seed("--only", "organizations")
    seed("--only", "rbac")  # no warehouses yet: the WAREHOUSES assignments are skipped, not made empty
    assert not RoleAssignment.objects.filter(user__username="abul").exists()
    seed()
    assert RoleAssignment.objects.get(user__username="abul", is_active=True).warehouse_links.count() == 1


def test_reset_removes_the_warehouses_and_a_reseed_brings_them_back():
    from core.common.seeding import SeedContext, seeders

    seed()
    (warehouses,) = seeders("warehouses")
    assert warehouses.reset is not None and warehouses.reset(SeedContext(profile="demo")) > 0
    assert Warehouse.objects.count() == 0 and Location.objects.count() == 0 and not ItemWarehousePolicy.objects.exists()
    assert RoleAssignment.objects.get(user__username="abul", is_active=True).warehouse_links.count() == 0
    seed()
    assert RoleAssignment.objects.get(user__username="abul", is_active=True).warehouse_links.count() == 1
