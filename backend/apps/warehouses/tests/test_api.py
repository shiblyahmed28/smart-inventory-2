"""Endpoints of 4.1: allowed (2xx), no permission (403), out of scope or another organization (404), invalid input
(400), conflicts (409)."""

from __future__ import annotations

import pytest

from apps.warehouses import services as wh
from apps.warehouses.models import Location
from core.audit.models import AuditLog
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

API = "/api/v1"
VIEW, CREATE, EDIT, MANAGE = (
    "warehouses.warehouse.view",
    "warehouses.warehouse.create",
    "warehouses.warehouse.edit",
    "warehouses.location.manage",
)


def url(route: str, pk=None, tail: str = "") -> str:
    return f"{API}/{route}/" + (f"{pk}/" if pk else "") + tail


def body(code: str = "WH-A", **extra) -> dict:
    return {"code": code, "name_en": f"Store {code}", **extra}


@pytest.fixture
def scoped(two_orgs, make_unit):
    """A client that holds every warehouse permission for one organization unit only, plus a warehouse inside that
    unit and one outside it."""
    org = two_orgs.a.organization
    mine, other = make_unit("MINE"), make_unit("OTHER")
    user = two_orgs.new_user()
    grant(user, org, [VIEW, CREATE, EDIT, MANAGE], "ORG_UNIT", default_org_unit=mine.pk)
    inside = wh.create_warehouse(two_orgs.a.user, org, body("IN", org_unit=mine.pk))
    outside = wh.create_warehouse(two_orgs.a.user, org, body("OUT", org_unit=other.pk))
    return client_for(user, org), mine, inside, outside


class TestWarehouses:
    def test_create_read_change_deactivate_reactivate(self, two_orgs):
        client = two_orgs.a.client
        created = client.post(url("warehouses"), body(warehouse_type="DEPOT", name_bn="গুদাম"), format="json")
        assert created.status_code == 201, created.content
        row = created.json()
        assert (row["code"], row["warehouse_type"], row["status"], row["is_active"], row["name_bn"]) == (
            "WH-A", "DEPOT", "ACTIVE", True, "গুদাম"
        )  # fmt: skip
        assert row["location_count"] == 0  # the four system locations are not counted
        assert client.get(url("warehouses", row["id"])).json()["code"] == "WH-A"
        changed = client.patch(
            url("warehouses", row["id"]), {"address": "Mirpur", "latitude": "23.8103"}, format="json"
        )
        assert changed.status_code == 200 and changed.json()["address"] == "Mirpur"
        assert changed.json()["latitude"] == "23.810300"
        assert client.delete(url("warehouses", row["id"])).json()["status"] == "INACTIVE"
        assert client.post(url("warehouses", row["id"], "reactivate/")).json()["status"] == "ACTIVE"
        assert AuditLog.objects.filter(object_id=row["id"], action="warehouses.warehouse.created").exists()

    def test_the_code_is_not_changed_by_a_patch(self, two_orgs):
        row = two_orgs.a.client.post(url("warehouses"), body(), format="json").json()
        res = two_orgs.a.client.patch(url("warehouses", row["id"]), {"code": "ZZ", "name_en": "Renamed"}, format="json")
        assert (res.json()["code"], res.json()["name_en"]) == ("WH-A", "Renamed")

    def test_status_is_changed_through_patch(self, two_orgs):
        row = two_orgs.a.client.post(url("warehouses"), body(), format="json").json()
        res = two_orgs.a.client.patch(url("warehouses", row["id"]), {"status": "MAINTENANCE"}, format="json")
        assert res.json()["status"] == "MAINTENANCE" and res.json()["is_active"] is True

    def test_a_status_change_by_patch_is_audited_like_the_status_actions(self, two_orgs):
        client = two_orgs.a.client
        row = client.post(url("warehouses"), body(), format="json").json()
        for status, action in (
            ("MAINTENANCE", "warehouses.warehouse.status_changed"),
            ("INACTIVE", "warehouses.warehouse.deactivated"),
            ("ACTIVE", "warehouses.warehouse.reactivated"),
        ):
            assert client.patch(url("warehouses", row["id"]), {"status": status}, format="json").status_code == 200
            assert AuditLog.objects.filter(action=action, object_id=row["id"]).count() == 1, action
        # a plain edit stays "updated"
        client.patch(url("warehouses", row["id"]), {"name_en": "Renamed"}, format="json")
        assert AuditLog.objects.filter(action="warehouses.warehouse.updated", object_id=row["id"]).exists()

    @pytest.mark.parametrize(
        "bad",
        [
            {},
            {"code": "WH-A"},
            {"code": "bad code", "name_en": "X"},
            {"code": "X", "name_en": "X", "warehouse_type": "CASTLE"},
            {"code": "X", "name_en": "X", "latitude": "95"},
            {"code": "X", "name_en": "X", "org_unit": "not-a-uuid"},
        ],
    )  # fmt: skip
    def test_invalid_input_is_400(self, two_orgs, bad):
        assert two_orgs.a.client.post(url("warehouses"), bad, format="json").status_code == 400

    def test_a_repeated_code_is_409(self, two_orgs):
        assert two_orgs.a.client.post(url("warehouses"), body(), format="json").status_code == 201
        again = two_orgs.a.client.post(url("warehouses"), body(), format="json")
        assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_code"

    def test_an_unknown_unit_is_400(self, two_orgs):
        res = two_orgs.a.client.post(
            url("warehouses"), body(org_unit="0192f4e0-0000-7000-8000-000000000000"), format="json"
        )
        assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == "org_unit"

    def test_no_permission_is_403(self, two_orgs):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url("warehouses")).status_code == 403
        assert nobody.post(url("warehouses"), body(), format="json").status_code == 403

    def test_a_viewer_cannot_write(self, two_orgs):
        row = two_orgs.a.client.post(url("warehouses"), body(), format="json").json()
        viewer = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert viewer.get(url("warehouses", row["id"])).status_code == 200
        assert viewer.post(url("warehouses"), body("B"), format="json").status_code == 403
        assert viewer.patch(url("warehouses", row["id"]), {"name_en": "x"}, format="json").status_code == 403
        assert viewer.delete(url("warehouses", row["id"])).status_code == 403
        assert viewer.post(url("warehouses", row["id"], "reactivate/")).status_code == 403

    def test_edit_is_not_create(self, two_orgs):
        editor = two_orgs.with_permissions(two_orgs.a.organization, [VIEW, EDIT])
        assert editor.post(url("warehouses"), body(), format="json").status_code == 403

    def test_another_organizations_warehouse_is_404(self, two_orgs):
        theirs = two_orgs.b.client.post(url("warehouses"), body(), format="json").json()
        for call in (
            lambda: two_orgs.a.client.get(url("warehouses", theirs["id"])),
            lambda: two_orgs.a.client.patch(url("warehouses", theirs["id"]), {"name_en": "x"}, format="json"),
            lambda: two_orgs.a.client.delete(url("warehouses", theirs["id"])),
            lambda: two_orgs.a.client.post(url("warehouses", theirs["id"], "reactivate/")),
            lambda: two_orgs.a.client.get(url("warehouses", theirs["id"], "locations/")),
        ):
            assert call().status_code == 404

    def test_a_unit_scoped_role_sees_only_its_unit(self, scoped):
        client, _, inside, outside = scoped
        listed = {r["code"] for r in client.get(url("warehouses")).json()["results"]}
        assert listed == {"IN"}
        assert client.get(url("warehouses", inside.pk)).status_code == 200
        for call in (
            client.get(url("warehouses", outside.pk)),
            client.patch(url("warehouses", outside.pk), {"name_en": "x"}, format="json"),
            client.delete(url("warehouses", outside.pk)),
            client.get(url("warehouses", outside.pk, "locations/")),
        ):
            assert call.status_code == 404

    def test_a_unit_scoped_role_creates_inside_its_unit_only(self, scoped, make_unit):
        client, mine, _, _ = scoped
        assert client.post(url("warehouses"), body("NEW", org_unit=str(mine.pk)), format="json").status_code == 201
        elsewhere = client.post(url("warehouses"), body("ELSE", org_unit=str(make_unit("ELSEWHERE").pk)), format="json")
        assert elsewhere.status_code == 400 and elsewhere.json()["error"]["details"][0]["field"] == "org_unit"
        nounit = client.post(url("warehouses"), body("NOUNIT"), format="json")
        assert nounit.status_code == 400
        detail = nounit.json()["error"]["details"][0]
        # a person who was not asked for a unit is told to choose one, not that "the unit was not found"
        assert detail["field"] == "org_unit" and detail["code"] == "required" and "Choose" in detail["message"]

    def test_filters_search_and_counts(self, two_orgs, make_location):
        client = two_orgs.a.client
        made = client.post(
            url("warehouses"), body("DHK-1", warehouse_type="DEPOT", name_bn="ঢাকা"), format="json"
        ).json()
        client.post(url("warehouses"), body("CTG-1", warehouse_type="SITE"), format="json")
        warehouse = wh.selectors.Warehouse.objects.get(pk=made["id"])
        make_location(warehouse, "A")
        assert len(client.get(url("warehouses") + "?search=dhk").json()["results"]) == 1
        assert len(client.get(url("warehouses") + "?search=ঢাকা").json()["results"]) == 1
        assert [r["code"] for r in client.get(url("warehouses") + "?warehouse_type=SITE").json()["results"]] == [
            "CTG-1"
        ]
        assert client.get(url("warehouses") + "?search=zzzz").json()["results"] == []
        assert client.get(url("warehouses", made["id"])).json()["location_count"] == 1
        client.delete(url("warehouses", made["id"]))
        assert [r["code"] for r in client.get(url("warehouses") + "?is_active=false").json()["results"]] == ["DHK-1"]


class TestLocations:
    @pytest.fixture
    def warehouse(self, two_orgs):
        return wh.create_warehouse(two_orgs.a.user, two_orgs.a.organization, body())

    def test_create_read_change_deactivate_reactivate(self, two_orgs, warehouse):
        client = two_orgs.a.client
        made = client.post(
            url("locations"), {"warehouse": str(warehouse.pk), "code": "a", "name_bn": "জোন এ"}, format="json"
        )
        assert made.status_code == 201, made.content
        zone = made.json()
        assert (zone["code"], zone["full_code"], zone["depth"], zone["level_name_en"], zone["warehouse_code"]) == (
            "A", "A", 1, "Zone", "WH-A"
        )  # fmt: skip
        child = client.post(
            url("locations"), {"warehouse": str(warehouse.pk), "parent": zone["id"], "code": "R1"}, format="json"
        ).json()
        assert (child["full_code"], child["depth"], child["level_name_en"], child["level_name_bn"]) == (
            "A-R1", 2, "Aisle", "আইল"
        )  # fmt: skip
        assert client.get(url("locations", child["id"])).json()["parent"] == zone["id"]
        changed = client.patch(
            url("locations", child["id"]),
            {"name_en": "Rack one", "is_pickable": False, "status": "MAINTENANCE"},
            format="json",
        )
        assert changed.status_code == 200
        assert (changed.json()["name_en"], changed.json()["is_pickable"], changed.json()["status"]) == (
            "Rack one", False, "MAINTENANCE"
        )  # fmt: skip
        assert client.delete(url("locations", child["id"])).json()["status"] == "INACTIVE"
        assert client.post(url("locations", child["id"], "reactivate/")).json()["status"] == "ACTIVE"

    def test_a_status_change_by_patch_is_audited_like_the_status_actions(self, two_orgs, warehouse, make_location):
        client = two_orgs.a.client
        place = make_location(warehouse, "A")
        for status, action in (
            ("BLOCKED", "warehouses.location.status_changed"),
            ("INACTIVE", "warehouses.location.deactivated"),
            ("ACTIVE", "warehouses.location.reactivated"),
        ):
            assert client.patch(url("locations", place.pk), {"status": status}, format="json").status_code == 200
            assert AuditLog.objects.filter(action=action, object_id=place.pk).count() == 1, action

    def test_capacity_round_trip(self, two_orgs, warehouse):
        from apps.masterdata import services as md

        pcs = md.create_uom(
            two_orgs.a.user, two_orgs.a.organization, {"code": "PCS", "name_en": "P", "uom_class": "COUNT"}
        )
        res = two_orgs.a.client.post(
            url("locations"),
            {"warehouse": str(warehouse.pk), "code": "A", "capacity_qty": "100", "capacity_uom": str(pcs.pk),
             "capacity_weight": "250.5", "capacity_volume": "3"},
            format="json",
        )  # fmt: skip
        assert res.status_code == 201, res.content
        assert (res.json()["capacity_qty"], res.json()["capacity_uom_code"], res.json()["capacity_weight"]) == (
            "100.000000", "PCS", "250.500000"
        )  # fmt: skip

    def test_list_filters_and_search(self, two_orgs, warehouse, make_location):
        zone = make_location(warehouse, "A")
        make_location(warehouse, "R1", zone)
        client = two_orgs.a.client
        rows = client.get(url("locations") + f"?warehouse={warehouse.pk}&system_type=").json()["results"]
        assert {r["full_code"] for r in rows} == {"A", "A-R1"}
        assert [r["full_code"] for r in client.get(url("locations") + "?search=r1").json()["results"]] == ["A-R1"]
        assert [r["code"] for r in client.get(url("locations") + f"?parent={zone.pk}").json()["results"]] == ["R1"]
        system = client.get(url("locations") + "?system_type=IN_TRANSIT").json()["results"]
        assert len(system) == 1 and system[0]["is_virtual"] is True and system[0]["level_name_en"] is None

    def test_the_tree_endpoint(self, two_orgs, warehouse, make_location):
        zone = make_location(warehouse, "A")
        make_location(warehouse, "R1", zone)
        tree = two_orgs.a.client.get(url("warehouses", warehouse.pk, "locations/")).json()
        assert [n["system_type"] for n in tree[:4]] == ["DISPATCH", "IN_TRANSIT", "QUARANTINE", "RECEIVING"]
        top = tree[-1]
        assert (top["full_code"], [c["full_code"] for c in top["children"]]) == ("A", ["A-R1"])
        assert top["children"][0]["level_name_en"] == "Aisle"

    def test_the_tree_hides_inactive_unless_asked(self, actor, two_orgs, warehouse, make_location):
        zone = make_location(warehouse, "A")
        wh.set_location_active(actor, zone, False)
        client = two_orgs.a.client
        assert all(n["system_type"] for n in client.get(url("warehouses", warehouse.pk, "locations/")).json())
        shown = client.get(url("warehouses", warehouse.pk, "locations/") + "?include_inactive=1").json()
        assert any(n["full_code"] == "A" for n in shown)

    def test_move(self, two_orgs, warehouse, make_location):
        a, b = make_location(warehouse, "A"), make_location(warehouse, "B")
        r1 = make_location(warehouse, "R1", a)
        client = two_orgs.a.client
        res = client.post(url("locations", r1.pk, "move/"), {"parent": str(b.pk)}, format="json")
        assert res.status_code == 200 and res.json()["full_code"] == "B-R1"
        up = client.post(url("locations", r1.pk, "move/"), {"parent": None}, format="json")
        assert up.status_code == 200 and up.json()["full_code"] == "R1" and up.json()["parent"] is None

    def test_a_cycle_is_400_and_a_clash_is_409(self, two_orgs, warehouse, make_location):
        a = make_location(warehouse, "A")
        r1 = make_location(warehouse, "R1", a)
        client = two_orgs.a.client
        cycle = client.post(url("locations", a.pk, "move/"), {"parent": str(r1.pk)}, format="json")
        assert cycle.status_code == 400 and cycle.json()["error"]["details"][0]["code"] == "cycle"
        make_location(warehouse, "R1")  # a top-level R1 now exists
        clash = client.post(url("locations", r1.pk, "move/"), {"parent": None}, format="json")
        assert clash.status_code == 409 and clash.json()["error"]["code"] == "duplicate_code"
        assert client.post(url("locations", r1.pk, "move/"), {}, format="json").status_code == 400

    @pytest.mark.parametrize(
        "bad",
        [
            {},
            {"code": "A-B"},
            {"code": "A", "capacity_weight": "-1"},
            {"code": "A", "capacity_qty": "5"},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, warehouse, bad):
        res = two_orgs.a.client.post(url("locations"), {"warehouse": str(warehouse.pk), **bad}, format="json")
        assert res.status_code == 400

    def test_a_repeated_code_is_409(self, two_orgs, warehouse):
        payload = {"warehouse": str(warehouse.pk), "code": "A"}
        assert two_orgs.a.client.post(url("locations"), payload, format="json").status_code == 201
        again = two_orgs.a.client.post(url("locations"), payload, format="json")
        assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_code"

    def test_a_system_location_cannot_be_deactivated_or_moved(self, two_orgs, warehouse, make_location):
        receiving = Location.objects.get(warehouse=warehouse, system_type="RECEIVING")
        client = two_orgs.a.client
        res = client.delete(url("locations", receiving.pk))
        assert res.status_code == 409 and res.json()["error"]["code"] == "system_location"
        zone = make_location(warehouse, "A")
        assert (
            client.post(url("locations", receiving.pk, "move/"), {"parent": str(zone.pk)}, format="json").status_code
            == 409
        )

    def test_no_permission_is_403(self, two_orgs, warehouse):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url("locations")).status_code == 403
        assert (
            nobody.post(url("locations"), {"warehouse": str(warehouse.pk), "code": "A"}, format="json").status_code
            == 403
        )
        assert nobody.post(url("locations", tail="bulk/"), {}, format="json").status_code == 403

    def test_a_viewer_cannot_write(self, two_orgs, warehouse, make_location):
        zone = make_location(warehouse, "A")
        viewer = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert viewer.get(url("locations", zone.pk)).status_code == 200
        assert (
            viewer.post(url("locations"), {"warehouse": str(warehouse.pk), "code": "B"}, format="json").status_code
            == 403
        )
        assert viewer.patch(url("locations", zone.pk), {"name_en": "x"}, format="json").status_code == 403
        assert viewer.delete(url("locations", zone.pk)).status_code == 403
        assert viewer.post(url("locations", zone.pk, "move/"), {"parent": None}, format="json").status_code == 403
        assert viewer.post(url("locations", zone.pk, "reactivate/")).status_code == 403

    def test_another_organization_is_404(self, two_orgs, warehouse, make_location):
        theirs_warehouse = wh.create_warehouse(two_orgs.b.user, two_orgs.b.organization, body("THEIRS"))
        theirs = make_location(theirs_warehouse, "A", owner=two_orgs.b.user)
        client = two_orgs.a.client
        assert client.get(url("locations", theirs.pk)).status_code == 404
        assert client.patch(url("locations", theirs.pk), {"name_en": "x"}, format="json").status_code == 404
        assert client.delete(url("locations", theirs.pk)).status_code == 404
        assert client.post(url("locations", theirs.pk, "move/"), {"parent": None}, format="json").status_code == 404
        assert client.post(url("locations", theirs.pk, "reactivate/")).status_code == 404
        # a warehouse of another organization named in the body
        res = client.post(url("locations"), {"warehouse": str(theirs_warehouse.pk), "code": "B"}, format="json")
        assert res.status_code == 404
        res = client.post(
            url("locations", tail="bulk/"),
            {"warehouse": str(theirs_warehouse.pk), "levels": [{"prefix": "R", "start": 1, "end": 2}]},
            format="json",
        )
        assert res.status_code == 404
        # a parent of another organization
        res = client.post(
            url("locations"), {"warehouse": str(warehouse.pk), "parent": str(theirs.pk), "code": "B"}, format="json"
        )
        assert res.status_code == 400 and res.json()["error"]["details"][0]["code"] == "not_found"

    def test_a_unit_scoped_role_reaches_only_locations_of_its_warehouses(self, scoped, make_location):
        client, _, inside, outside = scoped
        mine, theirs = make_location(inside, "A"), make_location(outside, "A")
        assert client.get(url("locations", mine.pk)).status_code == 200
        assert client.get(url("locations", theirs.pk)).status_code == 404
        listed = {r["id"] for r in client.get(url("locations")).json()["results"]}
        assert str(mine.pk) in listed and str(theirs.pk) not in listed
        assert client.patch(url("locations", theirs.pk), {"name_en": "x"}, format="json").status_code == 404
        assert client.post(url("locations", theirs.pk, "reactivate/")).status_code == 404
        assert (
            client.post(url("locations"), {"warehouse": str(outside.pk), "code": "B"}, format="json").status_code == 404
        )
        assert (
            client.post(url("locations"), {"warehouse": str(inside.pk), "code": "B"}, format="json").status_code == 201
        )

    def test_a_role_with_an_empty_warehouse_list_holds_the_permission_but_reaches_nothing(self, two_orgs, warehouse):
        # A role whose default list is empty reaches no warehouse (lists with warehouses: test_scope.py).
        client = two_orgs.with_permissions(two_orgs.a.organization, [VIEW, MANAGE], "WAREHOUSES")
        assert client.get(url("warehouses")).json()["results"] == []
        assert client.get(url("locations")).json()["results"] == []
        assert client.get(url("warehouses", warehouse.pk)).status_code == 404


class TestBulk:
    @pytest.fixture
    def warehouse(self, two_orgs):
        return wh.create_warehouse(two_orgs.a.user, two_orgs.a.organization, body())

    def post(self, client, warehouse, levels, **extra):
        return client.post(
            url("locations", tail="bulk/"), {"warehouse": str(warehouse.pk), "levels": levels, **extra}, format="json"
        )

    def test_fifty_locations_in_one_call(self, two_orgs, warehouse):
        res = self.post(two_orgs.a.client, warehouse, [{"prefix": "R", "start": 1, "end": 50}])
        assert res.status_code == 201, res.content
        assert res.json()["count"] == 50 and res.json()["preview"] is False
        assert Location.objects.filter(warehouse=warehouse, full_code__regex=r"^R\d+$").count() == 50

    def test_racks_and_shelves_under_a_parent(self, two_orgs, warehouse, make_location):
        zone = make_location(warehouse, "A")
        res = self.post(
            two_orgs.a.client,
            warehouse,
            [{"prefix": "R", "start": 1, "end": 10}, {"prefix": "S", "start": 1, "end": 5}],
            parent=str(zone.pk),
        )
        assert res.status_code == 201 and res.json()["count"] == 60
        assert "A-R10-S5" in res.json()["full_codes"]

    def test_preview(self, two_orgs, warehouse):
        res = self.post(two_orgs.a.client, warehouse, [{"codes": ["X", "Y"]}], preview=True)
        assert res.status_code == 200 and res.json()["full_codes"] == ["X", "Y"] and res.json()["count"] == 0
        assert not Location.objects.filter(warehouse=warehouse, code="X").exists()

    def test_existing_codes_are_409_unless_skipped(self, two_orgs, warehouse, make_location):
        make_location(warehouse, "R1")
        client = two_orgs.a.client
        clash = self.post(client, warehouse, [{"prefix": "R", "start": 1, "end": 3}])
        assert clash.status_code == 409 and clash.json()["error"]["code"] == "duplicate_code"
        ok = self.post(client, warehouse, [{"prefix": "R", "start": 1, "end": 3}], skip_existing=True)
        assert ok.status_code == 201 and (ok.json()["count"], ok.json()["existing"]) == (2, 1)

    @pytest.mark.parametrize(
        "levels", [[], [{}], [{"start": 3, "end": 1}], [{"prefix": "R", "start": 1, "end": 5000}], [{"codes": []}],
                   [{"codes": ["a-b"]}], [{"codes": ["X"]}] * 6]
    )  # fmt: skip
    def test_invalid_input_is_400(self, two_orgs, warehouse, levels):
        assert self.post(two_orgs.a.client, warehouse, levels).status_code == 400

    def test_a_missing_warehouse_is_400_and_an_unknown_one_404(self, two_orgs, warehouse):
        client = two_orgs.a.client
        assert (
            client.post(url("locations", tail="bulk/"), {"levels": [{"codes": ["X"]}]}, format="json").status_code
            == 400
        )
        missing = client.post(
            url("locations", tail="bulk/"),
            {"warehouse": "0192f4e0-0000-7000-8000-000000000000", "levels": [{"codes": ["X"]}]},
            format="json",
        )
        assert missing.status_code == 404

    def test_a_viewer_cannot(self, two_orgs, warehouse):
        viewer = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert self.post(viewer, warehouse, [{"codes": ["X"]}]).status_code == 403


class TestLevels:
    def test_defaults_then_rename_and_extend(self, two_orgs):
        client = two_orgs.a.client
        first = client.get(url("location-levels")).json()
        assert [r["name_en"] for r in first] == ["Zone", "Aisle", "Rack", "Shelf", "Bin"]
        res = client.put(
            url("location-levels"),
            {"levels": [{"name_en": "Building", "name_bn": "ভবন"}, {"name_en": "Floor"}, {"name_en": "Room"}]},
            format="json",
        )
        assert res.status_code == 200, res.content
        assert [(r["depth"], r["name_en"]) for r in res.json()] == [(1, "Building"), (2, "Floor"), (3, "Room")]
        assert res.json()[0]["name_bn"] == "ভবন"

    def test_in_use_levels_are_flagged_and_cannot_be_dropped(self, two_orgs, make_warehouse, make_location):
        zone = make_location(make_warehouse(), "A")
        make_location(zone.warehouse, "R1", zone)
        client = two_orgs.a.client
        rows = client.get(url("location-levels")).json()
        assert [r["in_use"] for r in rows] == [True, True, False, False, False]
        res = client.put(url("location-levels"), {"levels": [{"name_en": "Only"}]}, format="json")
        assert res.status_code == 409 and res.json()["error"]["code"] == "level_in_use"

    def test_in_use_ignores_warehouses_with_their_own_levels(self, actor, two_orgs, make_warehouse, make_location):
        """The organization's set is only used by warehouses that have no set of their own, like `set_levels` counts."""
        plain, own = make_warehouse("WH-1"), make_warehouse("WH-2")
        make_location(plain, "A")  # depth 1
        parent = None
        for number in range(1, 6):  # five deep in the warehouse that has its own set
            parent = make_location(own, f"D{number}", parent)
        wh.set_levels(actor, two_orgs.a.organization, own, [{"name_en": f"L{n}"} for n in range(1, 6)])
        rows = two_orgs.a.client.get(url("location-levels")).json()
        assert [r["in_use"] for r in rows] == [True, False, False, False, False]

    def test_in_use_counts_only_the_warehouses_the_caller_reaches(self, scoped, two_orgs, make_location):
        client, _, inside, outside = scoped
        make_location(inside, "A")  # depth 1, inside the scope
        deep = None
        for number in range(1, 4):  # depth 3, outside it
            deep = make_location(outside, f"D{number}", deep)
        mine = client.get(url("location-levels")).json()
        assert [r["in_use"] for r in mine] == [True, False, False, False, False]  # no word about the other unit
        everyone = two_orgs.a.client.get(url("location-levels")).json()
        assert [r["in_use"] for r in everyone] == [True, True, True, False, False]

    def test_levels_of_one_warehouse(self, two_orgs, make_warehouse):
        warehouse = make_warehouse()
        client = two_orgs.a.client
        res = client.put(
            url("location-levels"), {"warehouse": str(warehouse.pk), "levels": [{"name_en": "Hall"}]}, format="json"
        )
        assert res.status_code == 200 and [r["name_en"] for r in res.json()] == ["Hall"]
        assert [r["name_en"] for r in client.get(url("location-levels") + f"?warehouse={warehouse.pk}").json()] == [
            "Hall"
        ]
        assert len(client.get(url("location-levels")).json()) == 5
        cleared = client.put(url("location-levels"), {"warehouse": str(warehouse.pk), "levels": []}, format="json")
        assert len(cleared.json()) == 5

    @pytest.mark.parametrize("levels", [[], [{"name_en": " "}], [{"name_en": f"L{n}"} for n in range(11)], "x", [{}]])
    def test_invalid_input_is_400(self, two_orgs, levels):
        assert two_orgs.a.client.put(url("location-levels"), {"levels": levels}, format="json").status_code == 400
        assert two_orgs.a.client.put(url("location-levels"), {}, format="json").status_code == 400

    def test_permissions(self, two_orgs):
        org = two_orgs.a.organization
        assert two_orgs.nobody(org).get(url("location-levels")).status_code == 403
        viewer = two_orgs.with_permissions(org, [VIEW])
        assert viewer.get(url("location-levels")).status_code == 200
        assert viewer.put(url("location-levels"), {"levels": [{"name_en": "Z"}]}, format="json").status_code == 403

    def test_a_warehouse_of_another_organization_is_404(self, two_orgs):
        theirs = wh.create_warehouse(two_orgs.b.user, two_orgs.b.organization, body("THEIRS"))
        client = two_orgs.a.client
        assert client.get(url("location-levels") + f"?warehouse={theirs.pk}").status_code == 404
        res = client.put(url("location-levels"), {"warehouse": str(theirs.pk), "levels": []}, format="json")
        assert res.status_code == 404
        assert client.get(url("location-levels") + "?warehouse=nonsense").status_code == 404

    def test_a_unit_scoped_role_cannot_change_the_organizations_set(self, scoped, make_warehouse):
        client, _, inside, outside = scoped
        assert client.put(url("location-levels"), {"levels": [{"name_en": "Z"}]}, format="json").status_code == 403
        own = client.put(
            url("location-levels"), {"warehouse": str(inside.pk), "levels": [{"name_en": "Hall"}]}, format="json"
        )
        assert own.status_code == 200
        other = client.put(
            url("location-levels"), {"warehouse": str(outside.pk), "levels": [{"name_en": "Hall"}]}, format="json"
        )
        assert other.status_code == 404
