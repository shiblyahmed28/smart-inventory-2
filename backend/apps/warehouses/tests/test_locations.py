"""Location services (4.1): the tree, unique codes, status, cycle-safe moves, capacity columns."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.warehouses import services as wh
from apps.warehouses.models import Location
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db


class TestCreate:
    def test_a_tree_builds_full_codes_and_paths(self, warehouse, make_location):
        zone = make_location(warehouse, "A")
        rack = make_location(warehouse, "R2", zone)
        shelf = make_location(warehouse, "S4", rack)
        assert (zone.full_code, rack.full_code, shelf.full_code) == ("A", "A-R2", "A-R2-S4")
        assert (zone.depth, rack.depth, shelf.depth) == (1, 2, 3)
        assert shelf.path == f"/{zone.pk}/{rack.pk}/{shelf.pk}/" and shelf.parent == rack

    def test_the_name_defaults_to_the_code(self, warehouse, make_location):
        assert make_location(warehouse, "a1").name_en == "A1"
        assert make_location(warehouse, "B1", name_en="Bay one", name_bn="বে এক").name_bn == "বে এক"

    def test_code_is_unique_inside_the_warehouse(self, make_warehouse, make_location):
        one, two = make_warehouse("WH-1"), make_warehouse("WH-2")
        zone = make_location(one, "A")
        with pytest.raises(ConflictError) as exc:
            make_location(one, "A")
        assert exc.value.code == "duplicate_code"
        make_location(two, "A")  # another warehouse may use it
        make_location(one, "R1", zone)
        with pytest.raises(ConflictError):
            make_location(one, "R1", zone)  # same full code A-R1

    def test_the_same_segment_may_repeat_under_different_parents(self, warehouse, make_location):
        a, b = make_location(warehouse, "A"), make_location(warehouse, "B")
        assert make_location(warehouse, "S1", a).full_code == "A-S1"
        assert make_location(warehouse, "S1", b).full_code == "B-S1"

    def test_the_database_refuses_a_duplicate_full_code(self, warehouse, make_location):
        make_location(warehouse, "A")
        clone = Location(
            organization=warehouse.organization, warehouse=warehouse, code="A", full_code="A", name_en="clone"
        )
        with pytest.raises(IntegrityError), transaction.atomic():
            clone.save()

    @pytest.mark.parametrize("code", ["", "A-1", "has space", "x" * 21, "_A"])
    def test_bad_codes_are_refused(self, warehouse, make_location, code):
        with pytest.raises(ValidationFailed):
            make_location(warehouse, code)

    def test_the_levels_limit_the_depth(self, actor, org, warehouse, make_location):
        parent = None
        for number in range(1, 6):  # the five default levels
            parent = make_location(warehouse, f"L{number}", parent)
        with pytest.raises(ValidationFailed) as exc:
            make_location(warehouse, "L6", parent)
        assert exc.value.details[0]["code"] == "too_deep"
        wh.set_levels(actor, org, None, [{"name_en": n} for n in ("Zone", "Aisle", "Rack", "Shelf", "Bin", "Box")])
        assert make_location(warehouse, "L6", parent).depth == 6

    def test_a_parent_of_another_warehouse_is_not_found(self, make_warehouse, make_location):
        one, two = make_warehouse("WH-1"), make_warehouse("WH-2")
        zone = make_location(one, "A")
        with pytest.raises(ValidationFailed) as exc:
            make_location(two, "R1", zone)
        assert exc.value.details[0]["code"] == "not_found"

    def test_a_system_location_has_no_children(self, warehouse, make_location):
        receiving = Location.objects.get(warehouse=warehouse, system_type="RECEIVING")
        with pytest.raises(ValidationFailed) as exc:
            make_location(warehouse, "DOCK", receiving)
        assert exc.value.details[0]["code"] == "system_location"

    def test_a_system_code_cannot_be_taken_by_a_normal_location(self, warehouse, make_location):
        with pytest.raises(ConflictError):
            make_location(warehouse, "RECEIVING")

    def test_an_inactive_parent_cannot_hold_new_locations(self, actor, warehouse, make_location):
        zone = make_location(warehouse, "A")
        wh.set_location_active(actor, zone, False)
        with pytest.raises(ValidationFailed) as exc:
            make_location(warehouse, "R1", zone)
        assert exc.value.details[0]["code"] == "inactive"

    def test_is_audited(self, warehouse, make_location):
        zone = make_location(warehouse, "A")
        entry = AuditLog.objects.get(action="warehouses.location.created", object_id=zone.pk)
        assert entry.changes["after"]["full_code"] == "A"


class TestCapacity:
    def test_capacity_is_stored(self, actor, org, warehouse, make_location):
        from apps.masterdata import services as md

        pcs = md.create_uom(actor, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"})
        row = make_location(
            warehouse,
            "A",
            capacity_qty=Decimal("500"),
            capacity_uom=pcs.pk,
            capacity_weight="1200.5",
            capacity_volume="3",
        )
        row.refresh_from_db()
        assert (row.capacity_qty, row.capacity_uom, row.capacity_weight, row.capacity_volume) == (
            Decimal("500"), pcs, Decimal("1200.5"), Decimal("3")
        )  # fmt: skip

    def test_a_quantity_needs_its_unit(self, warehouse, make_location):
        with pytest.raises(ValidationFailed) as exc:
            make_location(warehouse, "A", capacity_qty=10)
        assert exc.value.details[0]["field"] == "capacity_uom"

    def test_negative_capacity_is_refused(self, warehouse, make_location):
        with pytest.raises(ValidationFailed):
            make_location(warehouse, "A", capacity_weight=-1)

    def test_a_unit_of_another_organization_is_not_found(self, two_orgs, warehouse, make_location):
        from apps.masterdata import services as md

        foreign = md.create_uom(
            two_orgs.b.user, two_orgs.b.organization, {"code": "PCS", "name_en": "P", "uom_class": "COUNT"}
        )
        with pytest.raises(ValidationFailed) as exc:
            make_location(warehouse, "A", capacity_qty=1, capacity_uom=foreign.pk)
        assert exc.value.details[0]["code"] == "not_found"

    def test_capacity_can_be_changed_and_cleared(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A", capacity_weight=100)
        wh.update_location(actor, row, {"capacity_weight": None, "capacity_volume": "2.5"})
        row.refresh_from_db()
        assert row.capacity_weight is None and row.capacity_volume == Decimal("2.5")


class TestUpdateAndStatus:
    def test_update_names_and_flags_but_not_the_code(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.update_location(actor, row, {"name_en": "Zone A", "name_bn": "জোন এ", "is_pickable": False, "code": "ZZ"})
        row.refresh_from_db()
        assert (row.code, row.full_code, row.name_en, row.is_pickable) == ("A", "A", "Zone A", False)

    def test_the_name_cannot_be_blanked(self, actor, warehouse, make_location):
        with pytest.raises(ValidationFailed):
            wh.update_location(actor, make_location(warehouse, "A"), {"name_en": ""})

    def test_deactivate_and_reactivate(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.set_location_active(actor, row, False)
        row.refresh_from_db()
        assert (row.status, row.is_active, row.deactivated_by) == ("INACTIVE", False, actor)
        wh.set_location_active(actor, row, True)
        row.refresh_from_db()
        assert (row.status, row.is_active, row.deactivated_at) == ("ACTIVE", True, None)

    def test_a_location_with_active_children_cannot_be_deactivated(self, actor, warehouse, make_location):
        zone = make_location(warehouse, "A")
        rack = make_location(warehouse, "R1", zone)
        with pytest.raises(ConflictError) as exc:
            wh.set_location_active(actor, zone, False)
        assert exc.value.code == "has_active_children"
        wh.set_location_active(actor, rack, False)
        wh.set_location_active(actor, zone, False)  # now it can
        with pytest.raises(ConflictError) as exc:
            wh.set_location_active(actor, rack, True)  # but a child cannot come back under an inactive parent
        assert exc.value.code == "parent_inactive"

    def test_a_system_location_cannot_be_deactivated(self, actor, warehouse):
        row = Location.objects.get(warehouse=warehouse, system_type="DISPATCH")
        with pytest.raises(ConflictError) as exc:
            wh.set_location_active(actor, row, False)
        assert exc.value.code == "system_location"
        wh.set_location_status(actor, row, "MAINTENANCE")  # other statuses are fine
        row.refresh_from_db()
        assert row.status == "MAINTENANCE" and row.is_active

    def test_status_through_update(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.update_location(actor, row, {"status": "BLOCKED"})
        row.refresh_from_db()
        assert row.status == "BLOCKED" and row.is_active
        assert AuditLog.objects.filter(object_id=row.pk, action="warehouses.location.updated").exists()

    def test_the_database_keeps_status_and_active_in_step(self, warehouse, make_location):
        row = make_location(warehouse, "A")
        row.is_active = False  # still ACTIVE: a contradiction
        with pytest.raises(IntegrityError), transaction.atomic():
            row.save()

    def test_reactivating_in_a_deactivated_warehouse_is_refused(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.set_location_active(actor, row, False)
        wh.set_warehouse_active(actor, warehouse, False)
        with pytest.raises(ConflictError) as exc:
            wh.set_location_active(actor, row, True)
        assert exc.value.code == "warehouse_inactive"

    def test_the_scope_is_checked(self, org, make_unit, make_warehouse, make_location, user_factory):
        mine, other = make_unit("MINE"), make_unit("OTHER")
        theirs = make_warehouse("THEIRS", org_unit=other.pk)
        row = make_location(theirs, "A")
        user = user_factory(username="unit_head")
        grant(user, org, ["warehouses.location.manage"], "ORG_UNIT", default_org_unit=mine.pk)
        with pytest.raises(PermissionDeniedError):
            wh.update_location(user, row, {"name_en": "x"})
        with pytest.raises(PermissionDeniedError):
            wh.create_location(user, theirs, {"code": "B"})


class TestMove:
    def build(self, warehouse, make_location):
        a, b = make_location(warehouse, "A"), make_location(warehouse, "B")
        r1 = make_location(warehouse, "R1", a)
        s1 = make_location(warehouse, "S1", r1)
        return a, b, r1, s1

    def test_a_subtree_follows_its_root(self, actor, warehouse, make_location):
        _a, b, r1, s1 = self.build(warehouse, make_location)
        moved = wh.move_location(actor, r1, b.pk)
        s1.refresh_from_db()
        assert (moved.full_code, moved.parent) == ("B-R1", b)
        assert (s1.full_code, s1.path) == ("B-R1-S1", f"/{b.pk}/{r1.pk}/{s1.pk}/")
        assert AuditLog.objects.filter(action="warehouses.location.moved", object_id=r1.pk).exists()

    def test_to_the_top(self, actor, warehouse, make_location):
        _, _, r1, s1 = self.build(warehouse, make_location)
        wh.move_location(actor, r1, None)
        r1.refresh_from_db(), s1.refresh_from_db()
        assert (r1.full_code, r1.depth, s1.full_code, s1.depth) == ("R1", 1, "R1-S1", 2)

    def test_under_itself_is_a_cycle(self, actor, warehouse, make_location):
        a, _, r1, s1 = self.build(warehouse, make_location)
        for target in (a, r1, s1):  # itself, a child, a grandchild
            with pytest.raises(ValidationFailed) as exc:
                wh.move_location(actor, a, target.pk)
            assert exc.value.details[0]["code"] == "cycle"
        a.refresh_from_db()
        assert a.parent is None and a.full_code == "A"  # nothing changed

    def test_a_mid_tree_node_cannot_go_under_its_own_descendant(self, actor, warehouse, make_location):
        _, _, r1, s1 = self.build(warehouse, make_location)
        with pytest.raises(ValidationFailed) as exc:
            wh.move_location(actor, r1, s1.pk)
        assert exc.value.details[0]["code"] == "cycle"

    def test_two_moves_one_after_the_other_cannot_make_a_loop(self, actor, warehouse, make_location):
        a, b, _, _ = self.build(warehouse, make_location)
        wh.move_location(actor, a, b.pk)  # A under B
        b.refresh_from_db()
        with pytest.raises(ValidationFailed) as exc:
            wh.move_location(actor, b, a.pk)  # B under A would close the loop
        assert exc.value.details[0]["code"] == "cycle"

    def test_a_clashing_full_code_is_a_conflict_and_changes_nothing(self, actor, warehouse, make_location):
        a, b, r1, s1 = self.build(warehouse, make_location)
        make_location(warehouse, "R1", b)  # B-R1 exists
        with pytest.raises(ConflictError) as exc:
            wh.move_location(actor, r1, b.pk)
        assert exc.value.code == "duplicate_code"
        r1.refresh_from_db(), s1.refresh_from_db()
        assert (r1.full_code, s1.full_code, r1.parent) == ("A-R1", "A-R1-S1", a)

    def test_too_deep_after_the_move_is_refused(self, actor, warehouse, make_location):
        chain = None
        for number in range(1, 4):
            chain = make_location(warehouse, f"C{number}", chain)  # three deep
        other = None
        for number in range(1, 4):
            other = make_location(warehouse, f"D{number}", other)
        assert other is not None
        top = Location.objects.get(warehouse=warehouse, code="C1")
        with pytest.raises(ValidationFailed) as exc:  # C1 (3 deep) under D3 (depth 3) would be 6 levels
            wh.move_location(actor, top, other.pk)
        assert exc.value.details[0]["code"] == "too_deep"

    def test_not_to_another_warehouse_or_a_system_location(self, actor, make_warehouse, make_location):
        one, two = make_warehouse("WH-1"), make_warehouse("WH-2")
        a, b = make_location(one, "A"), make_location(two, "B")
        with pytest.raises(ValidationFailed):
            wh.move_location(actor, a, b.pk)
        system = Location.objects.get(warehouse=one, system_type="RECEIVING")
        with pytest.raises(ValidationFailed):
            wh.move_location(actor, a, system.pk)
        with pytest.raises(ConflictError) as exc:
            wh.move_location(actor, system, a.pk)
        assert exc.value.code == "system_location"

    def test_into_an_inactive_parent_is_refused(self, actor, warehouse, make_location):
        _a, b, r1, _ = self.build(warehouse, make_location)
        wh.set_location_active(actor, b, False)
        with pytest.raises(ValidationFailed):
            wh.move_location(actor, r1, b.pk)
