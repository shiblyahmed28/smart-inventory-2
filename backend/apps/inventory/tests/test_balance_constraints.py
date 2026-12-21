"""5.1 acceptance: the balance table refuses a state the ledger rules forbid, whatever the code above it does."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.inventory.models import InventoryBalance, InventoryLot

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_balance(org, warehouse, location, item, statuses, dims):
    def build(**fields) -> InventoryBalance:
        return InventoryBalance.objects.create(
            organization=org,
            warehouse=warehouse,
            location=fields.pop("location", location),
            item=item,
            status=fields.pop("status", statuses["AVAILABLE"]),
            **{**dims, **fields},
        )

    return build


def test_a_normal_balance_is_accepted(make_balance):
    balance = make_balance(on_hand=Decimal("10"), reserved=Decimal("4"))
    assert balance.on_hand - balance.reserved == Decimal("6")  # available


def test_reserved_cannot_exceed_on_hand(make_balance):
    with pytest.raises(IntegrityError, match="inventory_balance_reserved_within_on_hand"), transaction.atomic():
        make_balance(on_hand=Decimal("3"), reserved=Decimal("3.000001"))


def test_reserved_cannot_exceed_on_hand_by_update(make_balance):
    balance = make_balance(on_hand=Decimal("3"), reserved=Decimal("3"))
    with pytest.raises(IntegrityError, match="inventory_balance_reserved_within_on_hand"), transaction.atomic():
        InventoryBalance.objects.filter(pk=balance.pk).update(on_hand=Decimal("2"))


def test_reserved_cannot_be_negative(make_balance):
    with pytest.raises(IntegrityError, match="inventory_balance_reserved_not_negative"), transaction.atomic():
        make_balance(on_hand=Decimal("3"), reserved=Decimal("-1"))


def test_on_hand_cannot_be_negative(make_balance):
    with pytest.raises(IntegrityError, match="inventory_balance_on_hand_not_negative"), transaction.atomic():
        make_balance(on_hand=Decimal("-0.000001"))


def test_on_hand_cannot_go_negative_by_update(make_balance):
    balance = make_balance(on_hand=Decimal("1"))
    with pytest.raises(IntegrityError, match="inventory_balance_on_hand_not_negative"), transaction.atomic():
        InventoryBalance.objects.filter(pk=balance.pk).update(on_hand=Decimal("-1"))


def test_a_warehouse_that_allows_negative_stock_may_go_below_zero(make_balance):
    balance = make_balance(on_hand=Decimal("-4"), allow_negative=True)
    assert balance.on_hand == Decimal("-4")


def test_nothing_can_be_reserved_against_negative_stock(make_balance):
    with pytest.raises(IntegrityError, match="inventory_balance_reserved_within_on_hand"), transaction.atomic():
        make_balance(on_hand=Decimal("-4"), reserved=Decimal("1"), allow_negative=True)
    with pytest.raises(IntegrityError, match="inventory_balance_reserved_within_on_hand"), transaction.atomic():
        make_balance(on_hand=Decimal("2"), reserved=Decimal("3"), allow_negative=True)  # the flag is no licence


def test_a_serialized_unit_never_goes_negative(make_balance):
    import uuid

    with pytest.raises(IntegrityError, match="inventory_balance_unit_not_negative"), transaction.atomic():
        make_balance(on_hand=Decimal("0"), allow_negative=True, unit_id=uuid.uuid4())


def test_one_balance_per_place_even_without_lot_and_unit(make_balance):
    make_balance(on_hand=Decimal("1"))
    with pytest.raises(IntegrityError, match="inventory_balance_key_uniq"), transaction.atomic():
        make_balance(on_hand=Decimal("2"))  # lot and unit are NULL on both: NULLS NOT DISTINCT


def test_the_same_item_in_another_status_or_lot_is_another_balance(make_balance, statuses, org, item):
    lot = InventoryLot.objects.create(organization=org, item=item, lot_no="L-1")

    make_balance(on_hand=Decimal("1"))
    make_balance(on_hand=Decimal("1"), status=statuses["DAMAGED"])
    make_balance(on_hand=Decimal("1"), lot=lot)
    assert InventoryBalance.objects.count() == 3


def test_quantities_keep_six_decimals_and_never_become_floats(make_balance):
    balance = make_balance(on_hand=Decimal("0.000001"), value=Decimal("12345678901234.123456"))
    balance.refresh_from_db()
    assert balance.on_hand == Decimal("0.000001") and balance.value == Decimal("12345678901234.123456")
    assert isinstance(balance.on_hand, Decimal)


def test_the_indexes_exist():
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indexname, indexdef FROM pg_indexes WHERE tablename IN "
            "('inventory_inventorymovement', 'inventory_inventorybalance')"
        )
        defs = dict(cursor.fetchall())
    assert "USING brin (posted_at)" in defs["inv_mov_posted_brin"]
    assert "(organization_id, item_id, warehouse_id, posted_at)" in defs["inv_mov_item_wh_time_idx"]
    assert "(organization_id, warehouse_id, item_id)" in defs["inv_bal_org_wh_item_idx"]
    assert "WHERE (on_hand > (0)::numeric)" in defs["inv_bal_in_stock_idx"]
    assert "NULLS NOT DISTINCT" in defs["inventory_balance_key_uniq"]
