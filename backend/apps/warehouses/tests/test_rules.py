"""`can_post_to` and the capacity check (4.1): what the posting service will ask before it writes."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.masterdata import services as md
from apps.warehouses import selectors as sel
from apps.warehouses import services as wh
from apps.warehouses.selectors import Direction, Usage
from core.common.exceptions import UnprocessableError
from core.settings_registry import services as settings_services

pytestmark = pytest.mark.django_db

IN, OUT = Direction.IN, Direction.OUT


def fresh(location):
    """The row as the posting service would load it (no cached relations)."""
    return type(location).objects.select_related("warehouse").get(pk=location.pk)


class TestCanPostTo:
    def test_an_active_location_takes_both(self, warehouse, make_location):
        row = fresh(make_location(warehouse, "A"))
        assert sel.can_post_to(row, IN) and sel.can_post_to(row, OUT)

    @pytest.mark.parametrize("status", ["INACTIVE", "BLOCKED"])
    def test_inactive_and_blocked_take_nothing(self, actor, warehouse, make_location, status):
        row = make_location(warehouse, "A")
        wh.set_location_status(actor, row, status)
        row = fresh(row)
        assert not sel.can_post_to(row, IN) and not sel.can_post_to(row, OUT)
        with pytest.raises(UnprocessableError) as exc:
            sel.ensure_can_post_to(row, IN)
        assert exc.value.code == "location_not_postable" and exc.value.status_code == 422

    def test_maintenance_lets_stock_leave_but_not_arrive(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.set_location_status(actor, row, "MAINTENANCE")
        row = fresh(row)
        assert sel.can_post_to(row, OUT) and not sel.can_post_to(row, IN)
        sel.ensure_can_post_to(row, OUT)
        with pytest.raises(UnprocessableError):
            sel.ensure_can_post_to(row, IN)

    def test_the_setting_lets_receipts_into_a_location_under_maintenance(self, actor, org, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.set_location_status(actor, row, "MAINTENANCE")
        settings_services.set_value(actor, "warehouses.maintenance_receipts", True, organization=org)
        assert sel.can_post_to(fresh(row), IN)

    def test_the_setting_can_differ_per_warehouse(self, actor, org, make_warehouse, make_location):
        open_wh, shut_wh = make_warehouse("WH-1"), make_warehouse("WH-2")
        rows = []
        for w in (open_wh, shut_wh):
            row = make_location(w, "A")
            wh.set_location_status(actor, row, "MAINTENANCE")
            rows.append(fresh(row))
        settings_services.set_value(
            actor, "warehouses.maintenance_receipts", True, organization=org, warehouse_id=open_wh.pk
        )
        assert sel.can_post_to(rows[0], IN) and not sel.can_post_to(rows[1], IN)

    def test_a_blocked_parent_blocks_everything_below_it(self, actor, warehouse, make_location):
        zone = make_location(warehouse, "A")
        shelf = make_location(warehouse, "S1", make_location(warehouse, "R1", zone))
        wh.set_location_status(actor, zone, "BLOCKED")
        assert not sel.can_post_to(fresh(shelf), IN) and not sel.can_post_to(fresh(shelf), OUT)

    def test_a_warehouse_under_maintenance_or_blocked_covers_its_locations(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A")
        wh.set_warehouse_status(actor, warehouse, "MAINTENANCE")
        assert sel.can_post_to(fresh(row), OUT) and not sel.can_post_to(fresh(row), IN)
        wh.set_warehouse_status(actor, warehouse, "BLOCKED")
        assert not sel.can_post_to(fresh(row), OUT)
        wh.set_warehouse_status(actor, warehouse, "ACTIVE")
        assert sel.can_post_to(fresh(row), IN)

    def test_the_worst_status_wins(self, actor, warehouse, make_location):
        zone = make_location(warehouse, "A")
        shelf = make_location(warehouse, "S1", zone)
        wh.set_location_status(actor, zone, "MAINTENANCE")
        wh.set_location_status(actor, shelf, "BLOCKED")
        assert not sel.can_post_to(fresh(shelf), OUT)

    def test_a_system_location_takes_stock(self, warehouse):
        from apps.warehouses.models import Location

        for kind in ("RECEIVING", "DISPATCH", "IN_TRANSIT", "QUARANTINE"):
            row = fresh(Location.objects.get(warehouse=warehouse, system_type=kind))
            assert sel.can_post_to(row, IN) and sel.can_post_to(row, OUT)

    def test_pickable_and_receivable_are_hints_not_posting_rules(self, actor, warehouse, make_location):
        row = make_location(warehouse, "A", is_pickable=False, is_receivable=False)
        assert sel.can_post_to(fresh(row), IN) and sel.can_post_to(fresh(row), OUT)

    def test_direction_accepts_the_plain_word(self, warehouse, make_location):
        assert sel.can_post_to(fresh(make_location(warehouse, "A")), "IN")


class TestCapacityCheck:
    @pytest.fixture
    def shelf(self, actor, org, warehouse, make_location):
        pcs = md.create_uom(actor, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"})
        return fresh(
            make_location(warehouse, "A", capacity_qty=100, capacity_uom=pcs.pk, capacity_weight=50, capacity_volume=2)
        )

    def test_fits(self, shelf):
        result = sel.capacity_check(shelf, current=Usage(qty=Decimal(60)), adding=Usage(qty=Decimal(40)))
        assert result.fits and not result.blocks and result.exceeded == ()  # exactly full is allowed

    def test_reports_which_capacities_are_exceeded(self, shelf):
        result = sel.capacity_check(
            shelf,
            current=Usage(qty=Decimal(90), weight=Decimal(10)),
            adding=Usage(qty=Decimal(11), weight=Decimal(5), volume=Decimal(3)),
        )
        assert result.exceeded == ("qty", "volume") and not result.fits

    def test_soft_is_the_default_and_only_warns(self, shelf):
        result = sel.ensure_capacity(shelf, current=Usage(), adding=Usage(qty=Decimal(500)))
        assert result.mode == "SOFT" and result.exceeded == ("qty",) and not result.blocks

    def test_hard_refuses(self, actor, org, shelf):
        settings_services.set_value(actor, "inventory.capacity_check", "HARD", organization=org)
        with pytest.raises(UnprocessableError) as exc:
            sel.ensure_capacity(shelf, current=Usage(), adding=Usage(weight=Decimal(51)))
        assert exc.value.code == "capacity_exceeded"
        sel.ensure_capacity(shelf, current=Usage(), adding=Usage(weight=Decimal(50)))  # at the limit is fine

    def test_hard_can_be_set_for_one_warehouse(self, actor, org, warehouse, shelf):
        settings_services.set_value(
            actor, "inventory.capacity_check", "HARD", organization=org, warehouse_id=warehouse.pk
        )
        with pytest.raises(UnprocessableError):
            sel.ensure_capacity(shelf, current=Usage(), adding=Usage(qty=Decimal(101)))

    def test_no_capacity_or_an_unknown_amount_is_not_checked(self, warehouse, make_location, shelf):
        bare = fresh(make_location(warehouse, "B"))
        assert sel.capacity_check(bare, current=Usage(), adding=Usage(qty=Decimal(10**9))).fits
        assert sel.capacity_check(shelf, current=Usage(), adding=Usage()).fits

    def test_an_invalid_setting_value_is_refused(self, actor, org):
        with pytest.raises(Exception):  # noqa: B017 - the registry raises its own validation error
            settings_services.set_value(actor, "inventory.capacity_check", "MAYBE", organization=org)
