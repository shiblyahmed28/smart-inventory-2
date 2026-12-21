"""Warehouse services (4.1): create with system locations and default levels, change, status, scope, audit."""

from __future__ import annotations

import pytest

from apps.warehouses import services as wh
from apps.warehouses.models import Location, LocationLevel, Warehouse
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db


class TestCreate:
    def test_creates_the_four_system_locations(self, warehouse):
        rows = {r.system_type: r for r in Location.objects.filter(warehouse=warehouse)}
        assert set(rows) == {"RECEIVING", "DISPATCH", "IN_TRANSIT", "QUARANTINE"}
        assert rows["IN_TRANSIT"].is_virtual and not rows["RECEIVING"].is_virtual
        assert all(r.full_code == r.system_type and r.depth == 1 and r.status == "ACTIVE" for r in rows.values())
        assert all(r.organization_id == warehouse.organization_id for r in rows.values())

    def test_system_locations_are_made_once(self, actor, warehouse):
        again = wh.ensure_system_locations(actor, warehouse)
        assert len(again) == 4 and Location.objects.filter(warehouse=warehouse).count() == 4

    def test_the_first_warehouse_creates_the_default_levels(self, org, make_warehouse):
        assert not LocationLevel.objects.filter(organization=org).exists()
        make_warehouse("WH-A")
        names = list(LocationLevel.objects.filter(organization=org, warehouse=None).values_list("name_en", flat=True))
        assert names == ["Zone", "Aisle", "Rack", "Shelf", "Bin"]
        make_warehouse("WH-B")
        assert LocationLevel.objects.filter(organization=org).count() == 5

    def test_code_is_upper_cased_and_names_kept(self, make_warehouse):
        w = make_warehouse("wh-c", name_bn="কেন্দ্রীয় গুদাম", warehouse_type="DEPOT", address="Dhaka")
        assert (w.code, w.name_bn, w.warehouse_type, w.status, w.is_active) == (
            "WH-C", "কেন্দ্রীয় গুদাম", "DEPOT", "ACTIVE", True
        )  # fmt: skip

    def test_duplicate_code_is_a_conflict_per_organization(self, two_orgs, make_warehouse):
        make_warehouse("WH-A")
        with pytest.raises(ConflictError) as exc:
            make_warehouse("WH-A")
        assert exc.value.code == "duplicate_code"
        other = make_warehouse("WH-A", organization=two_orgs.b.organization, owner=two_orgs.b.user)  # same code is fine
        assert other.organization == two_orgs.b.organization

    @pytest.mark.parametrize("code", ["", "-A", "has space", "x" * 41])
    def test_bad_code_is_refused(self, make_warehouse, code):
        with pytest.raises(ValidationFailed):
            make_warehouse(code)

    def test_a_name_is_required(self, actor, org):
        with pytest.raises(ValidationFailed):
            wh.create_warehouse(actor, org, {"code": "X", "name_en": "  "})

    def test_unknown_type_is_refused(self, make_warehouse):
        with pytest.raises(ValidationFailed):
            make_warehouse("X", warehouse_type="CASTLE")

    @pytest.mark.parametrize(("lat", "lng"), [(91, 0), (0, 181), (-91, 0)])
    def test_geo_out_of_range_is_refused(self, make_warehouse, lat, lng):
        with pytest.raises(ValidationFailed):
            make_warehouse("X", latitude=lat, longitude=lng)

    def test_the_unit_must_be_the_organizations_own(self, two_orgs, make_unit, make_warehouse):
        foreign = make_unit("FOREIGN", organization=two_orgs.b.organization)
        with pytest.raises(ValidationFailed) as exc:
            make_warehouse("X", org_unit=foreign.pk)
        assert exc.value.details[0]["field"] == "org_unit"

    def test_a_deactivated_unit_cannot_be_used(self, make_unit, make_warehouse):
        unit = make_unit()
        unit.is_active = False
        unit.save()
        with pytest.raises(ValidationFailed):
            make_warehouse("X", org_unit=unit.pk)

    def test_is_audited(self, warehouse):
        entry = AuditLog.objects.get(action="warehouses.warehouse.created", object_id=warehouse.pk)
        assert entry.changes["after"]["code"] == "WH-A"

    def test_system_actor_needs_no_permission(self, org):
        w = wh.create_warehouse(None, org, {"code": "SYS", "name_en": "System made"})
        assert AuditLog.objects.get(action="warehouses.warehouse.created", object_id=w.pk).actor_type == "SYSTEM"


class TestScope:
    def test_without_the_permission_nothing_is_written(self, two_orgs, org, user_factory):
        nobody = user_factory(username="nobody")
        grant(nobody, org, ["warehouses.warehouse.view"])
        with pytest.raises(PermissionDeniedError):
            wh.create_warehouse(nobody, org, {"code": "X", "name_en": "X"})
        assert not Warehouse.objects.exists()

    def test_a_unit_scoped_role_creates_only_inside_its_unit(self, org, make_unit, user_factory):
        mine, other = make_unit("MINE"), make_unit("OTHER")
        user = user_factory(username="unit_head")
        grant(user, org, ["warehouses.warehouse.create"], "ORG_UNIT", default_org_unit=mine.pk)
        made = wh.create_warehouse(user, org, {"code": "IN", "name_en": "In", "org_unit": mine.pk})
        assert made.org_unit == mine
        with pytest.raises(ValidationFailed):  # the other unit looks like it does not exist
            wh.create_warehouse(user, org, {"code": "OUT", "name_en": "Out", "org_unit": other.pk})
        with pytest.raises(ValidationFailed):  # no unit = organization-wide data
            wh.create_warehouse(user, org, {"code": "NONE", "name_en": "None"})

    def test_edit_outside_the_scope_is_refused(self, org, make_unit, make_warehouse, user_factory):
        mine, other = make_unit("MINE"), make_unit("OTHER")
        theirs = make_warehouse("THEIRS", org_unit=other.pk)
        user = user_factory(username="unit_head")
        grant(user, org, ["warehouses.warehouse.edit"], "ORG_UNIT", default_org_unit=mine.pk)
        with pytest.raises(PermissionDeniedError) as exc:
            wh.update_warehouse(user, theirs, {"name_en": "Hijacked"})
        assert exc.value.code == "scope_too_narrow"

    def test_moving_to_a_unit_outside_the_scope_is_refused(self, org, make_unit, make_warehouse, user_factory):
        mine, other = make_unit("MINE"), make_unit("OTHER")
        mine_wh = make_warehouse("MINE-WH", org_unit=mine.pk)
        user = user_factory(username="unit_head")
        grant(user, org, ["warehouses.warehouse.edit"], "ORG_UNIT", default_org_unit=mine.pk)
        with pytest.raises(ValidationFailed):
            wh.update_warehouse(user, mine_wh, {"org_unit": other.pk})
        with pytest.raises(PermissionDeniedError):  # taking it out of every unit would hide it from the unit's roles
            wh.update_warehouse(user, mine_wh, {"org_unit": None})


class TestUpdateAndStatus:
    def test_update_changes_everything_but_the_code(self, actor, warehouse, make_unit):
        unit = make_unit()
        wh.update_warehouse(
            actor, warehouse,
            {
                "name_en": "Main store", "name_bn": "প্রধান", "address": "Mirpur", "org_unit": unit.pk,
                "warehouse_type": "REGIONAL",
            },
        )  # fmt: skip
        warehouse.refresh_from_db()
        assert (warehouse.name_en, warehouse.org_unit, warehouse.warehouse_type, warehouse.code) == (
            "Main store", unit, "REGIONAL", "WH-A"
        )  # fmt: skip
        assert AuditLog.objects.filter(action="warehouses.warehouse.updated", object_id=warehouse.pk).exists()

    def test_the_name_cannot_be_blanked(self, actor, warehouse):
        with pytest.raises(ValidationFailed):
            wh.update_warehouse(actor, warehouse, {"name_en": " "})

    def test_deactivate_and_reactivate(self, actor, warehouse):
        wh.set_warehouse_active(actor, warehouse, False)
        warehouse.refresh_from_db()
        assert (warehouse.status, warehouse.is_active, warehouse.deactivated_by) == ("INACTIVE", False, actor)
        assert warehouse.deactivated_at is not None
        wh.set_warehouse_active(actor, warehouse, True)
        warehouse.refresh_from_db()
        assert (warehouse.status, warehouse.is_active, warehouse.deactivated_at) == ("ACTIVE", True, None)
        actions = list(AuditLog.objects.filter(object_id=warehouse.pk).values_list("action", flat=True))
        assert "warehouses.warehouse.deactivated" in actions and "warehouses.warehouse.reactivated" in actions

    def test_maintenance_and_blocked_keep_the_row_active(self, actor, warehouse):
        for status in ("MAINTENANCE", "BLOCKED"):
            wh.set_warehouse_status(actor, warehouse, status)
            warehouse.refresh_from_db()
            assert warehouse.status == status and warehouse.is_active
        assert (
            AuditLog.objects.filter(action="warehouses.warehouse.status_changed", object_id=warehouse.pk).count() == 2
        )

    def test_status_through_update_goes_the_same_way(self, actor, warehouse):
        wh.update_warehouse(actor, warehouse, {"status": "INACTIVE"})
        warehouse.refresh_from_db()
        assert warehouse.status == "INACTIVE" and not warehouse.is_active

    def test_unknown_status_is_refused(self, actor, warehouse):
        with pytest.raises(ValidationFailed):
            wh.set_warehouse_status(actor, warehouse, "ON_FIRE")

    def test_no_location_is_added_to_a_deactivated_warehouse(self, actor, warehouse, make_location):
        wh.set_warehouse_active(actor, warehouse, False)
        with pytest.raises(ConflictError) as exc:
            make_location(warehouse, "Z1")
        assert exc.value.code == "warehouse_inactive"
