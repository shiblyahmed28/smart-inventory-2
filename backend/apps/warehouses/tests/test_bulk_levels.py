"""Bulk creation of locations and the level names (4.1)."""

from __future__ import annotations

import pytest

from apps.warehouses import services as wh
from apps.warehouses.models import Location, LocationLevel
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db


def rack_and_shelf(racks: int = 10, shelves: int = 5) -> list[dict]:
    return [{"prefix": "R", "start": 1, "end": racks}, {"prefix": "S", "start": 1, "end": shelves}]


class TestBulk:
    def test_fifty_locations_in_one_call(self, actor, warehouse):
        result = wh.bulk_create_locations(
            actor, warehouse, parent_id=None, levels=[{"prefix": "R", "start": 1, "end": 50}]
        )
        assert len(result.created) == 50
        assert Location.objects.filter(warehouse=warehouse, parent=None).exclude(system_type__gt="").count() == 50
        assert {r.full_code for r in result.created} == {f"R{n}" for n in range(1, 51)}

    def test_racks_times_shelves(self, actor, warehouse, make_location):
        zone = make_location(warehouse, "A")
        result = wh.bulk_create_locations(actor, warehouse, parent_id=zone.pk, levels=rack_and_shelf())
        assert len(result.created) == 10 + 50
        shelf = Location.objects.get(warehouse=warehouse, full_code="A-R10-S5")
        assert shelf.parent is not None
        assert shelf.depth == 3 and shelf.parent.full_code == "A-R10" and shelf.name_en == "S5"
        assert shelf.path == f"/{zone.pk}/{shelf.parent_id}/{shelf.pk}/"
        assert Location.objects.filter(parent__full_code="A-R3").count() == 5

    def test_width_pads_the_numbers_and_codes_can_be_listed(self, actor, warehouse):
        result = wh.bulk_create_locations(
            actor, warehouse, parent_id=None,
            levels=[{"prefix": "R", "start": 1, "end": 3, "width": 2}, {"codes": ["TOP", "BOTTOM"]}],
        )  # fmt: skip
        assert [r.full_code for r in result.created][:3] == ["R01", "R02", "R03"]
        assert "R02-BOTTOM" in result.full_codes

    def test_one_audit_entry_for_the_call(self, actor, warehouse):
        wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=rack_and_shelf(2, 2))
        entries = AuditLog.objects.filter(action="warehouses.location.bulk_created", object_id=warehouse.pk)
        assert entries.count() == 1 and entries.get().changes["created"] == 6

    def test_all_or_nothing_when_a_code_exists(self, actor, warehouse, make_location):
        make_location(warehouse, "R3")
        before = Location.objects.count()
        with pytest.raises(ConflictError) as exc:
            wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=rack_and_shelf(5, 2))
        assert exc.value.code == "duplicate_code" and Location.objects.count() == before

    def test_skip_existing_builds_below_what_is_there(self, actor, warehouse, make_location):
        make_location(warehouse, "R1")
        result = wh.bulk_create_locations(
            actor, warehouse, parent_id=None, levels=rack_and_shelf(2, 2), skip_existing=True
        )
        assert result.existing == 1 and len(result.created) == 5  # R2 + 4 shelves under R1/R2... minus the existing R1
        assert Location.objects.filter(warehouse=warehouse, full_code="R1-S2").exists()
        assert Location.objects.filter(warehouse=warehouse, full_code="R1").count() == 1

    def test_preview_writes_nothing(self, actor, warehouse):
        before = Location.objects.count()
        result = wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=rack_and_shelf(), preview=True)
        assert result.created == [] and len(result.full_codes) == 60 and Location.objects.count() == before

    def test_too_many_in_one_call(self, actor, warehouse):
        with pytest.raises(ValidationFailed) as exc:
            wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=rack_and_shelf(50, 50))  # 50 + 2500
        assert exc.value.details[0]["code"] == "too_many"

    def test_deeper_than_the_levels_is_refused(self, actor, warehouse):
        levels = [{"codes": [f"X{n}"]} for n in range(6)]
        with pytest.raises(ValidationFailed) as exc:
            wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=levels)
        assert exc.value.details[0]["code"] == "too_deep"

    @pytest.mark.parametrize(
        "level",
        [
            {},
            {"start": 5, "end": 1},
            {"prefix": "R", "start": 1, "end": 2, "width": 0, "codes": []},
            {"codes": ["A", "A"]},
            {"codes": ["a-b"]},
            {"start": "1", "end": 3},
        ],
    )  # fmt: skip
    def test_bad_level_specs(self, actor, warehouse, level):
        with pytest.raises(ValidationFailed):
            wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=[level])

    def test_needs_at_least_one_level(self, actor, warehouse):
        with pytest.raises(ValidationFailed):
            wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=[])

    def test_the_parent_must_belong_to_the_warehouse(self, actor, make_warehouse, make_location):
        one, two = make_warehouse("WH-1"), make_warehouse("WH-2")
        zone = make_location(one, "A")
        with pytest.raises(ValidationFailed):
            wh.bulk_create_locations(actor, two, parent_id=zone.pk, levels=rack_and_shelf(1, 1))

    def test_needs_the_permission_in_scope(self, org, make_unit, make_warehouse, user_factory):
        theirs = make_warehouse("THEIRS", org_unit=make_unit("OTHER").pk)
        user = user_factory(username="unit_head")
        grant(user, org, ["warehouses.location.manage"], "ORG_UNIT", default_org_unit=make_unit("MINE").pk)
        with pytest.raises(PermissionDeniedError):
            wh.bulk_create_locations(user, theirs, parent_id=None, levels=rack_and_shelf(1, 1))


class TestLevels:
    def test_defaults_and_rename(self, actor, org, warehouse):
        assert [r.name_en for r in wh.selectors.level_rows(org)] == ["Zone", "Aisle", "Rack", "Shelf", "Bin"]
        names = [{"name_en": "Building", "name_bn": "ভবন"}, {"name_en": "Floor"}, {"name_en": "Room"}]
        wh.set_levels(actor, org, None, names)
        rows = wh.selectors.level_rows(org)
        assert [(r.depth, r.name_en) for r in rows] == [(1, "Building"), (2, "Floor"), (3, "Room")]
        assert rows[0].name_bn == "ভবন"
        assert LocationLevel.objects.filter(organization=org).count() == 3  # extra levels were removed
        assert AuditLog.objects.filter(action="warehouses.levels.changed").exists()

    def test_before_anything_is_saved_the_defaults_are_returned(self, org):
        rows = wh.selectors.level_rows(org)
        assert len(rows) == 5 and all(r.pk is None or r.name_en for r in rows)

    def test_a_level_in_use_cannot_be_dropped(self, actor, org, warehouse, make_location):
        make_location(warehouse, "A")
        make_location(warehouse, "R1", Location.objects.get(warehouse=warehouse, code="A"))
        with pytest.raises(ConflictError) as exc:
            wh.set_levels(actor, org, None, [{"name_en": "Only one"}])
        assert exc.value.code == "level_in_use"
        wh.set_levels(actor, org, None, [{"name_en": "Zone"}, {"name_en": "Rack"}])  # two still cover the tree

    def test_a_warehouse_can_have_its_own_levels(self, actor, org, make_warehouse, make_location):
        one, two = make_warehouse("WH-1"), make_warehouse("WH-2")
        wh.set_levels(actor, org, one, [{"name_en": "Hall"}, {"name_en": "Bay"}])
        assert [r.name_en for r in wh.selectors.level_rows(org, one.pk)] == ["Hall", "Bay"]
        assert len(wh.selectors.level_rows(org, two.pk)) == 5  # the other follows the organization
        hall = make_location(one, "H1")
        make_location(one, "B1", hall)
        with pytest.raises(ValidationFailed):  # only two levels there
            make_location(one, "X1", Location.objects.get(warehouse=one, full_code="H1-B1"))
        wh.set_levels(actor, org, one, [])  # back to the organization's set
        assert len(wh.selectors.level_rows(org, one.pk)) == 5

    def test_an_empty_default_set_is_refused(self, actor, org):
        with pytest.raises(ValidationFailed):
            wh.set_levels(actor, org, None, [])

    def test_at_most_ten_levels_and_names_are_required(self, actor, org):
        with pytest.raises(ValidationFailed):
            wh.set_levels(actor, org, None, [{"name_en": f"L{n}"} for n in range(11)])
        with pytest.raises(ValidationFailed):
            wh.set_levels(actor, org, None, [{"name_en": " "}])

    def test_the_default_set_needs_an_organization_wide_role(self, org, make_unit, user_factory):
        user = user_factory(username="unit_head")
        grant(user, org, ["warehouses.location.manage"], "ORG_UNIT", default_org_unit=make_unit("MINE").pk)
        with pytest.raises(PermissionDeniedError):
            wh.set_levels(user, org, None, [{"name_en": "Zone"}])

    def test_the_level_name_shows_on_the_tree(self, actor, org, warehouse, make_location):
        wh.set_levels(actor, org, None, [{"name_en": "Building", "name_bn": "ভবন"}, {"name_en": "Floor"}])
        building = make_location(warehouse, "B1")
        make_location(warehouse, "F1", building)
        tree = wh.selectors.location_tree(warehouse)
        user_nodes = [n for n in tree if not n["system_type"]]
        assert user_nodes[0]["level_name_en"] == "Building" and user_nodes[0]["level_name_bn"] == "ভবন"
        assert user_nodes[0]["children"][0]["level_name_en"] == "Floor"
        assert [n["system_type"] for n in tree[:4]] == ["DISPATCH", "IN_TRANSIT", "QUARANTINE", "RECEIVING"]
        assert tree[0]["level_name_en"] is None  # a system location has no level
