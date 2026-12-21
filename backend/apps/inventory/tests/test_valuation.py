"""Valuation inside the posting service (5.3): the three methods, the pools, reversal and the locks on the method."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction

from apps.inventory import selectors
from apps.inventory.models import CostLayer, CostLayerConsumption, ItemValuation, LedgerImmutableError
from apps.inventory.services.posting import reverse_transaction
from core.common.exceptions import IdempotencyConflict, UnprocessableError
from core.organizations import services as organizations
from core.organizations.models import Organization
from core.settings_registry import services as settings_services

from .world import build_world

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def receive(world, qty, cost, **extra):
    return world.post(
        "RECEIPT", world.line(qty, target=extra.pop("to", world.a), unit_cost=D(cost), **extra)
    ).transaction


def pool(world, **extra):
    return ItemValuation.objects.get(organization=world.org, item=world.item, **extra)


def money(txn):
    txn.refresh_from_db()
    return txn.total_value


def healthy(world):
    assert selectors.ledger_mismatches() == []
    assert not ItemValuation.objects.for_org(world.org).filter(value__lt=0).exists()


# ---------------------------------------------------------------- CONCEPT §42
@pytest.mark.parametrize(("method", "issued"), [("WEIGHTED_AVERAGE", "1650"), ("FIFO", "1600")])
def test_concept_42_two_lots_of_one_item(world, method, issued):
    world.use(method)
    receive(world, 100, "10")
    receive(world, 100, "12")
    row = pool(world)
    assert (row.qty, row.value, row.avg_cost, row.method) == (200, 2200, 11, method)
    txn = world.issue(150).transaction
    assert money(txn) == D(issued)
    assert txn.movements.get().value_delta == -D(issued)
    assert pool(world).value == 2200 - D(issued)
    healthy(world)


def test_concept_42_specific_identification_keeps_each_lots_cost(world):
    world.use("SPECIFIC")
    pen = world.new_item("Matador Pen", tracking_mode="LOT")
    first, second = world.lot(pen, "001"), world.lot(pen, "002")
    receive(world, 100, "10", item=pen, lot_id=first)
    receive(world, 100, "12", item=pen, lot_id=second)
    assert {(r.lot_id, r.value) for r in ItemValuation.objects.for_org(world.org)} == {(first, 1000), (second, 1200)}
    txn = world.post("ISSUE", world.line(100, item=pen, source=world.a, lot_id=second)).transaction
    assert money(txn) == 1200 and ItemValuation.objects.get(organization=world.org, lot_id=first).value == 1000
    healthy(world)


# ---------------------------------------------------------------- FIFO
def test_fifo_issue_across_three_layers(world):
    world.use("FIFO")
    for cost in ("1", "2", "3"):
        receive(world, 10, cost)
    assert money(world.issue(25).transaction) == 10 + 20 + 15
    layers = list(CostLayer.objects.for_org(world.org).order_by("received_at"))
    assert [(x.remaining_qty, x.remaining_value) for x in layers] == [(0, 0), (0, 0), (5, 15)]
    used = CostLayerConsumption.objects.for_org(world.org).order_by("layer__received_at")
    assert [(c.qty, c.value) for c in used] == [(10, 10), (10, 20), (5, 15)]
    healthy(world)


def test_fifo_remainders_are_not_lost_to_rounding(world):
    world.use("FIFO")
    world.post("RECEIPT", world.line(3, target=world.a, unit_cost=D("3.333333")))
    values = [money(world.issue(1).transaction) for _ in range(3)]
    assert sum(values) == D("9.999999") and pool(world).value == 0
    healthy(world)


def test_a_consumption_is_append_only(world):
    world.use("FIFO")
    receive(world, 2, "1")
    world.issue(1)
    row = CostLayerConsumption.objects.for_org(world.org).get()
    with pytest.raises(LedgerImmutableError):
        row.save()
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM inventory_costlayerconsumption")


# ---------------------------------------------------------------- transfers carry cost
def far_place(world):
    from apps.warehouses import services as wh

    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    return far, wh.create_location(world.actor, far, {"code": "IN"})


def dispatch(world, qty, there):
    return world.post(
        "TRANSFER_DISPATCH", world.line(qty, source=world.a, target=there, to_status="IN_TRANSIT")
    ).transaction


@pytest.mark.parametrize(("method", "carried"), [("WEIGHTED_AVERAGE", 165), ("FIFO", 160)])
def test_with_a_pool_per_warehouse_a_transfer_carries_its_cost(world, method, carried):
    world.use(method, scope="WAREHOUSE")
    far, there = far_place(world)
    receive(world, 10, "10")
    receive(world, 10, "12")
    assert money(dispatch(world, 15, there)) == carried
    assert pool(world, warehouse=far).value == carried
    assert pool(world, warehouse=world.warehouse).value == 220 - carried
    if method == "FIFO":  # the layers arrive with their age
        ages = CostLayer.objects.filter(valuation__warehouse=far).values_list("received_at", flat=True)
        assert len(set(ages)) == 2
    healthy(world)


def test_with_one_pool_a_move_changes_no_average_and_no_layer(world):
    world.use("FIFO")
    receive(world, 10, "10")
    before = list(CostLayer.objects.for_org(world.org).values_list("remaining_qty", "remaining_value"))
    txn = world.post("STATUS_CHANGE", world.line(4, source=world.a, target=world.a, to_status="DAMAGED")).transaction
    assert sorted(m.value_delta for m in txn.movements.all()) == [-40, 40] and money(txn) == 40
    assert list(CostLayer.objects.for_org(world.org).values_list("remaining_qty", "remaining_value")) == before
    assert (pool(world).qty, pool(world).value) == (10, 100)
    healthy(world)


# ---------------------------------------------------------------- incoming without a price, other units
def test_stock_without_a_price_comes_in_at_the_current_cost(world):
    receive(world, 10, "7")
    world.receive(10)
    assert (pool(world).value, pool(world).avg_cost) == (140, 7)


def test_the_price_is_per_entered_unit(world):
    world.post("RECEIPT", world.line(2, target=world.a, uom=world.box, unit_cost=D("120")))
    movement_cost = ItemValuation.objects.for_org(world.org).get()
    assert (movement_cost.qty, movement_cost.value, movement_cost.avg_cost) == (24, 240, 10)


# ---------------------------------------------------------------- never negative
@pytest.mark.parametrize("method", ["WEIGHTED_AVERAGE", "FIFO"])
def test_negative_stock_has_no_value_and_the_covering_receipt_loses_it(world, method):
    world.use(method)
    world.allow_negative()
    receive(world, 2, "10")
    assert money(world.issue(5).transaction) == 20
    assert (pool(world).qty, pool(world).value) == (-3, 0)
    assert money(receive(world, 5, "10")) == 20  # three of the five only cover the deficit
    assert (pool(world).qty, pool(world).value) == (2, 20)
    healthy(world)


# ---------------------------------------------------------------- reversal
@pytest.mark.parametrize("method", ["WEIGHTED_AVERAGE", "FIFO"])
def test_reversing_an_issue_restores_value_and_layers(world, method):
    world.use(method)
    receive(world, 10, "1")
    receive(world, 10, "2")
    layers = sorted(CostLayer.objects.for_org(world.org).values_list("remaining_qty", "remaining_value"))
    issue = world.issue(15).transaction
    reversal = reverse_transaction(issue, world.actor, "not collected").transaction
    assert money(reversal) == money(issue)
    assert (pool(world).qty, pool(world).value) == (20, 30)
    assert sorted(CostLayer.objects.for_org(world.org).values_list("remaining_qty", "remaining_value")) == layers
    healthy(world)


def test_reversing_a_receipt_takes_its_own_cost_out(world):
    receive(world, 100, "10")
    second = receive(world, 100, "20")
    reverse_transaction(second, world.actor, "wrong")
    assert (pool(world).qty, pool(world).value, pool(world).avg_cost) == (100, 1000, 10)
    healthy(world)


def test_a_weighted_average_reversal_never_leaves_value_without_stock(world):
    first = receive(world, 100, "10")
    receive(world, 100, "20")
    world.issue(100)  # at 15: 1500 left for 100 units, more than the first receipt's 1000
    reversal = reverse_transaction(first, world.actor, "wrong").transaction
    assert reversal.movements.get().value_delta == -1500
    assert (pool(world).qty, pool(world).value) == (0, 0)
    healthy(world)


def test_fifo_refuses_to_reverse_a_receipt_that_was_used(world):
    world.use("FIFO")
    first = receive(world, 10, "1")
    receive(world, 10, "2")
    issue = world.issue(5).transaction
    before = world.counts()
    with pytest.raises(UnprocessableError) as error:
        reverse_transaction(first, world.actor, "wrong")
    assert error.value.code == "cost_layer_consumed" and world.counts() == before
    reverse_transaction(issue, world.actor, "undo the use first")
    reverse_transaction(first, world.actor, "wrong")
    assert (pool(world).qty, pool(world).value) == (10, 20)
    healthy(world)


def test_fifo_reverses_a_document_that_used_its_own_receipt(world):
    world.use("FIFO")
    txn = world.post(
        "ADJUSTMENT", world.line(5, target=world.a, unit_cost=D("2")), world.line(3, source=world.a),
        reason_code="COUNT_CORRECTION",
    ).transaction  # fmt: skip
    reverse_transaction(txn, world.actor, "wrong")
    assert (pool(world).qty, pool(world).value) == (0, 0)
    healthy(world)


@pytest.mark.parametrize("method", ["WEIGHTED_AVERAGE", "FIFO"])
def test_reversing_a_transfer_between_pools(world, method):
    world.use(method, scope="WAREHOUSE")
    far, there = far_place(world)
    receive(world, 10, "3")
    reverse_transaction(dispatch(world, 4, there), world.actor, "wrong")
    assert (pool(world, warehouse=world.warehouse).value, pool(world, warehouse=far).value) == (30, 0)
    healthy(world)


# ---------------------------------------------------------------- the usual stock cases, with money
def test_a_refusal_writes_no_valuation_and_a_replay_counts_once(world):
    key = str(uuid.uuid4())
    line = world.line(5, target=world.a, unit_cost=D("2"))
    world.post("RECEIPT", line, key=key)
    assert world.post("RECEIPT", line, key=key).replayed and pool(world).value == 10
    with pytest.raises(IdempotencyConflict):
        world.post("RECEIPT", world.line(5, target=world.a, unit_cost=D("3")), key=key)
    with pytest.raises(UnprocessableError):
        world.issue(6)
    assert (pool(world).qty, pool(world).value, pool(world).version) == (5, 10, 2)


def test_ledger_verify_checks_values(world, capsys):
    world.use("FIFO")
    receive(world, 5, "2")
    call_command("ledger_verify")
    capsys.readouterr()
    ItemValuation.objects.for_org(world.org).update(value=11)
    with pytest.raises(CommandError):
        call_command("ledger_verify")
    errors = capsys.readouterr().err
    assert "VALUATION" in errors and "LAYERS" in errors


# ---------------------------------------------------------------- the choices are fixed by the first posting
def test_the_method_and_scope_change_until_the_first_posting_only(world):
    organizations.update_organization(world.actor, world.org, {"valuation_method": "FIFO"})
    settings_services.set_value(world.actor, "valuation.average_scope", "WAREHOUSE", organization=world.org)
    receive(world, 1, "1")
    with pytest.raises(UnprocessableError) as error:
        organizations.update_organization(world.actor, world.org, {"valuation_method": "WEIGHTED_AVERAGE"})
    assert error.value.code == "locked_after_posting"
    for value in ("ORGANIZATION", None):
        with pytest.raises(UnprocessableError):
            settings_services.set_value(world.actor, "valuation.average_scope", value, organization=world.org)
    # saying the same again is not a change
    organizations.update_organization(world.actor, world.org, {"valuation_method": "FIFO", "name_en": "Renamed"})
    settings_services.set_value(world.actor, "valuation.average_scope", "WAREHOUSE", organization=world.org)


def test_the_database_also_refuses_a_change_of_method(world):
    world.receive(1)
    with pytest.raises(DatabaseError), transaction.atomic():
        Organization.objects.filter(pk=world.org.pk).update(valuation_method="FIFO")
