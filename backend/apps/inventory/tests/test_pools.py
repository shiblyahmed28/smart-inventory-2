"""CR-101: stock pool and grade as ledger dimensions, through the posting service and the documents."""

from __future__ import annotations

import uuid
from dataclasses import replace
from decimal import Decimal

import pytest

from apps.inventory import selectors
from apps.inventory.models import InventoryBalance, ItemPool, StockGrade, StockPool, TransactionLine
from apps.inventory.services import reservations
from apps.inventory.services.documents import pool_move
from apps.inventory.services.documents.drafts import DocumentLine
from apps.inventory.services.posting import reverse_transaction
from core.common.exceptions import IdempotencyConflict, NotFoundError, UnprocessableError, ValidationFailed

from .world import build_world

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def petty(world):
    return StockPool.objects.create(organization=world.org, code="PETTY", name_en="Petty")


@pytest.fixture
def used(world):
    return StockGrade.objects.create(organization=world.org, code="SH", name_en="Second-hand")


def held(world, location=None):
    """{(pool code, grade code): on hand} of the item at a location."""
    rows = InventoryBalance.objects.filter(
        organization=world.org, location=location or world.a, item=world.item
    ).select_related("pool", "grade")
    return {(r.pool.code, r.grade.code): r.on_hand for r in rows}


def move(world, qty, **to):
    return world.post("POOL_MOVE", world.line(qty, source=world.a, target=world.a, **to))


def test_the_same_item_in_two_pools_is_two_balances(world, petty):
    world.receive(5)
    world.post("RECEIPT", world.line(3, target=world.a, pool_id=petty.pk))
    assert held(world) == {("GENERAL", "STANDARD"): 5, ("PETTY", "STANDARD"): 3}
    assert selectors.ledger_mismatches() == []


def test_negative_stock_is_checked_per_pool_and_grade(world, petty, used):
    world.receive(5)
    world.post("RECEIPT", world.line(1, target=world.a, pool_id=petty.pk))
    before = world.counts()
    for dimension in ({"pool_id": petty.pk}, {"grade_id": used.pk}):
        with pytest.raises(UnprocessableError) as error:
            world.post("ISSUE", world.line(2, source=world.a, **dimension))
        assert error.value.code == "insufficient_stock"
    assert world.counts()[:3] == before[:3]


def test_a_pool_move_changes_pool_and_grade_and_is_reversed_back(world, petty, used):
    world.receive(5)
    result = move(world, 2, to_pool_id=petty.pk, to_grade_id=used.pk)
    assert result.transaction.number.startswith("PMV-")
    assert held(world) == {("GENERAL", "STANDARD"): 3, ("PETTY", "SH"): 2}
    line = TransactionLine.objects.get(txn=result.transaction)
    assert (line.to_pool_id, line.to_grade_id) == (petty.pk, used.pk)
    reverse_transaction(result.transaction, world.actor, "wrong pool")
    assert held(world) == {("GENERAL", "STANDARD"): 5, ("PETTY", "SH"): 0}
    assert selectors.ledger_mismatches() == []


def test_a_pool_move_needs_something_to_change_and_enough_stock(world, petty):
    world.receive(1)
    with pytest.raises(ValidationFailed):
        move(world, 1)
    with pytest.raises(UnprocessableError):
        move(world, 2, to_pool_id=petty.pk)
    assert held(world) == {("GENERAL", "STANDARD"): 1}


def test_only_a_pool_move_names_a_destination_pool(world, petty):
    with pytest.raises(ValidationFailed):
        world.post("RECEIPT", world.line(1, target=world.a, to_pool_id=petty.pk))


def test_a_replay_is_the_same_request_and_another_pool_is_not(world, petty):
    line = world.line(2, target=world.a)
    first = world.post("RECEIPT", line, key="k1")
    assert world.post("RECEIPT", line, key="k1").replayed
    assert first.transaction.pk is not None
    with pytest.raises(IdempotencyConflict):
        world.post("RECEIPT", replace(line, pool_id=petty.pk), key="k1")


def test_an_item_with_a_pool_list_is_refused_elsewhere(world, petty):
    ItemPool.objects.create(organization=world.org, item=world.item, pool=petty)
    with pytest.raises(UnprocessableError) as error:
        world.receive(1)
    assert error.value.code == "pool_not_allowed"
    world.post("RECEIPT", world.line(1, target=world.a, pool_id=petty.pk))


def test_a_deactivated_pool_takes_no_stock_but_can_be_emptied(world, petty):
    world.post("RECEIPT", world.line(2, target=world.a, pool_id=petty.pk))
    petty.deactivate(world.actor)
    with pytest.raises(ValidationFailed):
        world.post("RECEIPT", world.line(1, target=world.a, pool_id=petty.pk))
    world.post("ISSUE", world.line(2, source=world.a, pool_id=petty.pk))
    assert held(world) == {("PETTY", "STANDARD"): 0}


def test_another_organizations_pool_is_not_found(world, two_orgs):
    other = build_world(two_orgs.b.user, two_orgs.b.organization)
    theirs = StockPool.objects.create(organization=other.org, code="X", name_en="X")
    with pytest.raises(NotFoundError):
        world.post("RECEIPT", world.line(1, target=world.a, pool_id=theirs.pk))


def test_a_reservation_holds_only_its_pool(world, petty):
    world.post("RECEIPT", world.line(2, target=world.a, pool_id=petty.pk))
    with pytest.raises(UnprocessableError):
        reservations.reserve(world.actor, world.org, [reservations.Hold(world.a.pk, world.item.pk, D(1))])
    hold = reservations.Hold(world.a.pk, world.item.pk, D(2), pool_id=petty.pk)
    (row,) = reservations.reserve(world.actor, world.org, [hold])
    assert row.pool_id == petty.pk
    assert selectors.ledger_mismatches() == []
    reservations.release(world.actor, world.org, row.pk)
    assert selectors.ledger_mismatches() == []


def test_a_pool_move_document_posts_once(world, petty, two_orgs):
    world.receive(5)
    draft = pool_move.create(
        world.actor,
        world.org,
        world.warehouse.pk,
        {},
        [DocumentLine(world.item.pk, D(2), location_id=world.a.pk, to_pool_id=petty.pk)],
    )
    key = str(uuid.uuid4())
    document, result = pool_move.post(world.actor, world.org, draft.pk, draft.etag, key)
    assert document.number.startswith("PMV-") and result is not None
    assert held(world) == {("GENERAL", "STANDARD"): 3, ("PETTY", "STANDARD"): 2}
