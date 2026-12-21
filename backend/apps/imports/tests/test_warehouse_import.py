"""Importing and exporting warehouses and locations (4.2): the same services as the screens, tree order, round trip."""

from __future__ import annotations

import pytest

from apps.imports import services
from apps.warehouses import services as wh
from apps.warehouses.models import Location, Warehouse
from core.common.exceptions import PermissionDeniedError
from core.organizations.models import OrgUnit
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db


@pytest.fixture
def unit(org):
    return OrgUnit.objects.create(organization=org, code="HO", name_en="Head Office", type="HQ")


def wh_row(**over):
    return {
        "code": "WH-A",
        "name_en": "Central Store",
        "name_bn": "কেন্দ্রীয় স্টোর",
        "warehouse_type": "CENTRAL",
        "org_unit": "HO",
        **over,
    }


def test_a_warehouse_file_creates_warehouses_with_their_system_locations(org, unit, sheet, run):
    rows = [
        wh_row(),
        wh_row(
            code="WH-B",
            name_en="Depot",
            warehouse_type="DEPOT",
            org_unit="",
            status="MAINTENANCE",
            latitude="22.3569",
            longitude="91.7832",
        ),
    ]
    checked = run("WAREHOUSE", sheet("WAREHOUSE", rows))
    assert (checked.created_count, checked.error_count) == (
        2,
        0,
    ) and Warehouse.objects.count() == 0  # a check writes nothing
    job = run("WAREHOUSE", sheet("WAREHOUSE", rows), commit=True)
    assert job.status == "COMPLETED", job.failure
    a, b = Warehouse.objects.get(code="WH-A"), Warehouse.objects.get(code="WH-B")
    assert a.org_unit_id == unit.pk and a.name_bn == "কেন্দ্রীয় স্টোর" and a.locations.count() == 4
    assert b.status == "MAINTENANCE" and b.org_unit_id is None and str(b.latitude) == "22.356900"


def test_a_warehouse_file_changes_only_what_differs_and_a_blank_unit_leaves_it(org, actor, unit, sheet, run):
    wh.create_warehouse(actor, org, {"code": "WH-A", "name_en": "Old", "org_unit": unit.pk})
    job = run(
        "WAREHOUSE", sheet("WAREHOUSE", [wh_row(name_en="New name", org_unit="", warehouse_type="")]), commit=True
    )
    assert (job.updated_count, job.error_count) == (1, 0), job.failure
    found = Warehouse.objects.get(code="WH-A")
    assert found.name_en == "New name" and found.org_unit_id == unit.pk
    again = run("WAREHOUSE", sheet("WAREHOUSE", [wh_row(name_en="New name", org_unit="", warehouse_type="")]))
    assert again.unchanged_count == 1


def test_a_status_of_inactive_deactivates(org, actor, sheet, run):
    wh.create_warehouse(actor, org, {"code": "WH-A", "name_en": "Store"})
    run("WAREHOUSE", sheet("WAREHOUSE", [wh_row(org_unit="", status="INACTIVE")]), commit=True)
    found = Warehouse.objects.get(code="WH-A")
    assert found.status == "INACTIVE" and not found.is_active


def test_bad_warehouse_cells_are_row_errors(org, unit, sheet, run):
    rows = [wh_row(org_unit="NOPE"), wh_row(code="WH-B", warehouse_type="CASTLE"), wh_row(code="WH-C", latitude="123")]
    job = run("WAREHOUSE", sheet("WAREHOUSE", rows), mode="PER_ROW")
    assert job.error_count == 3 and job.created_count == 0
    errors = {r.row_number: r.errors[0]["column"] for r in job.rows.all()}
    assert errors == {2: "org_unit", 3: "warehouse_type", 4: "latitude"}


@pytest.fixture
def store(org, actor, base_data):
    return wh.create_warehouse(actor, org, {"code": "WH-A", "name_en": "Store"})


def loc_row(full_code, **over):
    return {"warehouse": "WH-A", "full_code": full_code, **over}


def test_locations_are_made_from_the_top_down_whatever_the_order_of_the_file(store, sheet, run):
    rows = [
        loc_row("A-01-R1"),
        loc_row("A", name_en="Zone A"),
        loc_row("A-01"),
        loc_row("A-01-R2", capacity_qty="100", capacity_uom="PCS"),
    ]
    job = run("LOCATION", sheet("LOCATION", rows), commit=True)
    assert (job.status, job.created_count, job.error_count) == ("COMPLETED", 4, 0), job.failure
    found = {loc.full_code: loc for loc in Location.objects.filter(warehouse=store, system_type="")}
    assert set(found) == {"A", "A-01", "A-01-R1", "A-01-R2"}
    assert (
        found["A-01-R1"].parent_id == found["A-01"].pk
        and found["A"].name_en == "Zone A"
        and found["A-01-R1"].name_en == "R1"
    )
    assert str(found["A-01-R2"].capacity_qty) == "100.000000" and found["A-01-R2"].capacity_uom_id is not None


def test_a_location_whose_parent_does_not_exist_is_a_row_error(store, sheet, run):
    job = run("LOCATION", sheet("LOCATION", [loc_row("A-01-R1")]), mode="PER_ROW")
    row = job.rows.get()
    assert job.error_count == 1 and row.errors[0]["code"] == "parent_missing"


def test_system_locations_are_neither_imported_nor_exported(store, sheet, run, actor, org):
    job = run("LOCATION", sheet("LOCATION", [loc_row("RECEIVING")]), mode="PER_ROW")
    assert job.error_count == 1 and job.rows.get().errors[0]["code"] == "system_location"
    wh.create_location(actor, store, {"code": "A"})
    assert [
        r["full_code"]
        for r in __import__("apps.imports.entities", fromlist=["x"]).ENTITIES["LOCATION"].export_rows(org)
    ] == ["A"]


def test_bad_location_cells_are_row_errors(store, sheet, run):
    rows = [
        loc_row("A"),
        loc_row("B", capacity_qty="5"),
        loc_row("C", capacity_uom="NOPE"),
        loc_row("D", status="MOON"),
        loc_row("e-f"),
    ]
    job = run("LOCATION", sheet("LOCATION", rows), mode="PER_ROW")
    assert job.created_count == 1  # only A
    assert {r.row_number: r.errors[0]["column"] for r in job.rows.filter(outcome="ERROR")} == {
        3: "capacity_uom",
        4: "capacity_uom",
        5: "status",
        6: "full_code",
    }


def test_an_existing_location_is_changed_and_a_repeat_is_unchanged(store, actor, sheet, run):
    wh.create_location(actor, store, {"code": "A"})
    rows = [loc_row("A", name_en="Zone A", is_pickable="no", capacity_weight="900", status="BLOCKED")]
    job = run("LOCATION", sheet("LOCATION", rows), commit=True)
    assert (job.updated_count, job.error_count) == (1, 0), job.failure
    found = Location.objects.get(warehouse=store, full_code="A")
    assert (found.name_en, found.is_pickable, str(found.capacity_weight), found.status) == (
        "Zone A",
        False,
        "900.000000",
        "BLOCKED",
    )
    assert run("LOCATION", sheet("LOCATION", rows)).unchanged_count == 1


def test_the_export_is_a_valid_import_that_changes_nothing(org, actor, store, run):
    zone = wh.create_location(actor, store, {"code": "A", "name_bn": "জোন", "capacity_weight": "5.5"})
    wh.create_location(actor, store, {"code": "R1", "parent": zone.pk, "is_receivable": False})
    for kind in ("WAREHOUSE", "LOCATION"):
        job = run(kind, services.export_file(actor, org, kind))
        assert (job.created_count, job.updated_count, job.error_count) == (0, 0, 0), kind
        assert job.unchanged_count >= 1


def test_importing_needs_the_warehouse_permissions_organization_wide(two_orgs, org, store, sheet):
    user = two_orgs.new_user()
    grant(user, org, ["imports.job.run", "warehouses.warehouse.view"], "ORGANIZATION")
    with pytest.raises(PermissionDeniedError):  # the view permission is not enough to change locations
        services.create_job(user, org, "LOCATION", "ALL_OR_NOTHING", "l.xlsx", sheet("LOCATION", [loc_row("A")]))
    assert services.export_file(user, org, "LOCATION")  # exporting needs only the view permission


def test_a_location_import_locks_the_warehouses_it_touches_in_id_order_before_its_first_row(
    org, actor, store, base_data, sheet, run, monkeypatch
):
    """Re-review of phase 4 (S1): an import holds its warehouse locks until it ends, so two imports that touch the same
    warehouses must take them in the same order."""
    other = wh.create_warehouse(actor, org, {"code": "WH-B", "name_en": "Second"})
    taken: list[list] = []
    seen_rows: list[int] = []
    real = wh.lock_warehouses

    def spy(ids):
        seen_rows.append(Location.objects.filter(system_type="").count())  # no row has been written yet
        locked = real(ids)
        taken.append([w.pk for w in locked])  # the order in which the rows were locked
        return locked

    monkeypatch.setattr(wh, "lock_warehouses", spy)
    rows = [
        loc_row("A"),
        loc_row("A", warehouse="WH-B"),
        loc_row("A-01"),
        loc_row("Z"),
        loc_row("A-01", warehouse="WH-B"),
    ]
    job = run("LOCATION", sheet("LOCATION", rows), commit=True)
    assert job.status == "COMPLETED", job.failure
    assert taken and all(ids == sorted(ids) for ids in taken)  # always in the order of the ids
    assert all(set(ids) == {store.pk, other.pk} for ids in taken)  # only the warehouses the file names
    assert seen_rows[0] == 0  # before the first row of the check run
