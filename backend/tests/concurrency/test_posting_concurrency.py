"""Postings from separate processes at the same moment (5.2): each has its own interpreter, connection and transaction,
like two gunicorn workers."""

from __future__ import annotations

import multiprocessing
import uuid
from decimal import Decimal
from typing import Any

import pytest
from django.db import connections

from apps.inventory import selectors
from apps.inventory.models import (
    CostLayer,
    CostLayerConsumption,
    InventoryBalance,
    InventoryTransaction,
    InventoryUnit,
)
from apps.inventory.services.documents import drafts, opening, returns, stock_out
from apps.inventory.services.posting import reverse_transaction
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.common.exceptions import ApiError
from core.organizations.tests.factories import make_member, make_org

pytestmark = pytest.mark.django_db(transaction=True)


def _child(call, barrier, queue, index: int) -> None:
    try:
        barrier.wait(timeout=30)
        queue.put((index, "ok", call()))
    except ApiError as error:
        queue.put((index, "refused", error.code))
    except BaseException as error:  # reported to the test
        queue.put((index, "crashed", repr(error)))
    finally:
        connections.close_all()


def run_together(*calls) -> list[tuple[str, Any]]:
    """Fork one process per call and start them together; (outcome, value) in the order given."""
    context = multiprocessing.get_context("fork")
    barrier, queue = context.Barrier(len(calls)), context.Queue()
    connections.close_all()  # a forked child must not inherit the parent's socket
    processes = [context.Process(target=_child, args=(c, barrier, queue, i)) for i, c in enumerate(calls)]
    for process in processes:
        process.start()
    answers = sorted(queue.get(timeout=60) for _ in calls)
    for process in processes:
        process.join(timeout=30)
    assert not [a for a in answers if a[1] == "crashed"], answers
    return [(outcome, value) for _, outcome, value in answers]


@pytest.fixture
def world(user_factory):
    owner = user_factory(username="owner", is_super_admin=True)
    organization = make_org("ORG-C")
    make_member(owner, organization)
    return build_world(owner, organization)


def test_two_issues_that_together_exceed_the_stock_exactly_one_wins(world):
    world.receive(5)
    results = run_together(lambda: str(world.issue(4).transaction.pk), lambda: str(world.issue(4).transaction.pk))
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert ("refused", "insufficient_stock") in results
    assert world.on_hand() == 1 and InventoryTransaction.objects.filter(txn_type="ISSUE").count() == 1
    assert selectors.ledger_mismatches() == []


def test_many_receipts_into_a_new_balance_all_land(world):
    results = run_together(*[lambda: world.receive(1).transaction.number for _ in range(6)])
    assert [o for o, _ in results] == ["ok"] * 6, results
    assert len({number for _, number in results}) == 6 and world.on_hand() == 6
    assert selectors.ledger_mismatches() == []


def test_two_fifo_issues_never_take_the_same_layer_twice(world):
    world.use("FIFO")
    world.post("RECEIPT", world.line(5, target=world.a, unit_cost=Decimal(1)))
    world.post("RECEIPT", world.line(5, target=world.b, unit_cost=Decimal(2)))

    def issue(place):
        return str(world.issue(4, frm=place).transaction.total_value)

    results = run_together(lambda: issue(world.a), lambda: issue(world.b))
    assert [o for o, _ in results] == ["ok", "ok"], results
    # one took 4 of the oldest layer (4.00), the other its last unit and 3 of the next (7.00)
    assert sorted(Decimal(v) for _, v in results) == [4, 7]
    layers = CostLayer.objects.for_org(world.org).order_by("received_at")
    assert [(x.remaining_qty, x.remaining_value) for x in layers] == [(0, 0), (2, 4)]
    assert CostLayerConsumption.objects.for_org(world.org).count() == 3
    assert selectors.ledger_mismatches() == []


def test_opposite_moves_do_not_deadlock(world):
    world.receive(50, to=world.a)
    world.receive(50, to=world.b)

    def moves(source, target):
        for _ in range(10):
            world.post("TRANSFER_DISPATCH", world.line(1, source=source, target=target))
        return "done"

    results = run_together(lambda: moves(world.a, world.b), lambda: moves(world.b, world.a))
    assert [o for o, _ in results] == ["ok", "ok"], results
    assert (world.on_hand(world.a), world.on_hand(world.b)) == (50, 50)
    assert selectors.ledger_mismatches() == []


def test_one_key_sent_twice_at_once_posts_once(world):
    key = str(uuid.uuid4())

    def send():
        result = world.receive(5, key=key)
        return (str(result.transaction.pk), result.replayed)

    results = run_together(send, send)
    assert [o for o, _ in results] == ["ok", "ok"], results
    assert results[0][1][0] == results[1][1][0]
    assert sorted(value[1] for _, value in results) == [False, True]
    assert world.on_hand() == 5


def test_two_reversals_of_one_transaction_exactly_one_wins(world):
    txn = world.receive(5).transaction
    results = run_together(*[lambda: reverse_transaction(txn, world.actor, "x").transaction.number for _ in range(2)])
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert world.on_hand() == 0 and selectors.ledger_mismatches() == []


def test_a_place_cannot_be_deactivated_while_stock_is_arriving(world):
    results = run_together(
        lambda: world.receive(5).transaction.number,
        lambda: wh.set_location_active(world.actor, world.a, False).status,
    )
    world.a.refresh_from_db()
    # whichever came first wins: never an inactive place holding stock
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert (world.a.status == "INACTIVE") == (world.on_hand() == 0)


def test_two_receipts_of_one_returned_unit_exactly_one_wins(world):
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    unit = world.receive(1, item=camera).transaction.lines.get().unit_id
    world.post("ISSUE", world.line(1, item=camera, source=world.a, unit_id=unit))

    def back(place):
        return lambda: world.post("RETURN", world.line(1, item=camera, target=place, unit_id=unit)).transaction.number

    results = run_together(back(world.a), back(world.b))
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert InventoryBalance.objects.filter(unit_id=unit, on_hand__gt=0).count() == 1
    assert selectors.ledger_mismatches() == []


def test_receipts_at_once_get_different_oids(world):
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    results = run_together(*[lambda: world.receive(1, item=camera).transaction.number for _ in range(2)])
    assert [o for o, _ in results] == ["ok", "ok"], results
    assert len(set(InventoryUnit.objects.for_org(world.org).values_list("oid", flat=True))) == 2


def test_two_openings_of_one_item_at_once_exactly_one_wins(world):
    line = opening.OpeningLine(item_id=world.item.pk, location_id=world.a.pk, qty=Decimal(5), unit_cost=Decimal(1))

    def post() -> str:
        key = str(uuid.uuid4())
        result = opening.post_opening(world.actor, world.org, world.warehouse.pk, (line,), key)
        return str(result.transaction.pk)

    results = run_together(post, post)
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert ("refused", "already_opened") in results
    assert world.on_hand() == 5 and selectors.ledger_mismatches() == []


def test_one_draft_posted_twice_at_once_exactly_one_wins(world):
    world.receive(5)
    line = drafts.DocumentLine(item_id=world.item.pk, location_id=world.a.pk, qty=Decimal(2))
    header = {"counterparty_id": world.receiver.pk}
    document = stock_out.create(world.actor, world.org, world.warehouse.pk, header, (line,))

    def post() -> str:
        _, result = stock_out.post(world.actor, world.org, document.pk, "1", str(uuid.uuid4()))
        assert result is not None
        return str(result.transaction.pk)

    results = run_together(post, post)
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert world.on_hand() == 3 and selectors.ledger_mismatches() == []


def test_two_drafts_that_together_exceed_the_stock_exactly_one_posts(world):
    world.receive(5)
    line = drafts.DocumentLine(item_id=world.item.pk, location_id=world.a.pk, qty=Decimal(4))
    header = {"counterparty_id": world.receiver.pk}
    ids = [stock_out.create(world.actor, world.org, world.warehouse.pk, header, (line,)).pk for _ in range(2)]

    def post(pk):
        return lambda: stock_out.post(world.actor, world.org, pk, "1", str(uuid.uuid4()))[0].number

    results = run_together(*[post(pk) for pk in ids])
    assert ("refused", "insufficient_stock") in results and sorted(o for o, _ in results) == ["ok", "refused"]
    assert world.on_hand() == 1 and selectors.ledger_mismatches() == []


def test_two_inspections_of_the_same_returned_stock_exactly_one_wins(world):
    header = {"counterparty_id": world.receiver.pk}
    line = drafts.DocumentLine(item_id=world.item.pk, location_id=world.a.pk, qty=Decimal(4))
    document = returns.create(world.actor, world.org, world.warehouse.pk, header, (line,))
    returns.post(world.actor, world.org, document.pk, "1", str(uuid.uuid4()))
    wanted = [returns.Inspection(document.lines.get().pk, "AVAILABLE", Decimal(3))]

    def inspect() -> str:
        return returns.inspect(world.actor, world.org, document.pk, wanted, str(uuid.uuid4())).transaction.number

    results = run_together(inspect, inspect)
    assert sorted(o for o, _ in results) == ["ok", "refused"], results
    assert world.on_hand() == 3 and selectors.ledger_mismatches() == []
