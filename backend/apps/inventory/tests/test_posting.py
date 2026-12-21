"""`post_transaction()` and `reverse_transaction()` (5.2)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command
from django.db import OperationalError

from apps.inventory import events as events_of_inventory
from apps.inventory import selectors
from apps.inventory.models import InventoryBalance, InventoryMovement, InventoryTransaction
from apps.inventory.services import posting
from apps.inventory.services.posting import reverse_transaction
from apps.masterdata import services as md
from apps.warehouses import services as wh
from core.audit.models import AuditLog
from core.common import events
from core.common.exceptions import (
    IdempotencyConflict,
    InvalidState,
    NotFoundError,
    UnprocessableError,
    ValidationFailed,
)

from .world import build_world

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def foreign(two_orgs):
    return build_world(two_orgs.b.user, two_orgs.b.organization)


# ---------------------------------------------------------------- happy path
def test_receipt_writes_the_document_the_ledger_and_the_balance(world):
    result = world.receive(5)
    txn = result.transaction
    txn.refresh_from_db()
    assert not result.replayed and result.warnings == ()
    assert txn.state == "POSTED" and txn.posted_by == world.actor and txn.number.startswith("RCV-")
    assert txn.total_value == 0  # no price given and the item has no standard cost
    movement = txn.movements.get()
    assert (movement.qty_delta, movement.balance_after, movement.value_delta) == (5, 5, 0)
    assert world.on_hand() == 5
    world.item.refresh_from_db()
    assert world.item.has_movements
    assert AuditLog.objects.filter(action="inventory.transaction.posted", object_id=txn.pk).exists()
    assert selectors.ledger_mismatches() == []


def test_numbers_are_taken_in_sequence_and_a_failure_leaves_no_gap(world):
    first = world.receive(1).transaction.number
    with pytest.raises(UnprocessableError):
        world.issue(100)
    second = world.receive(1).transaction.number
    assert int(second.rsplit("-", 1)[1]) == int(first.rsplit("-", 1)[1]) + 1


def test_quantities_are_converted_to_the_base_unit(world):
    result = world.post("RECEIPT", world.line(2, target=world.a, uom=world.box))
    line = result.transaction.lines.get()
    assert (line.qty, line.base_qty, world.on_hand()) == (2, 24, 24)


def test_transfer_between_places_and_status_change(world):
    world.receive(10)
    world.post("TRANSFER_DISPATCH", world.line(4, source=world.a, target=world.b, to_status="IN_TRANSIT"))
    assert (world.on_hand(), world.on_hand(world.b, status="IN_TRANSIT")) == (6, 4)
    world.post("STATUS_CHANGE", world.line(1, source=world.a, target=world.a, to_status="DAMAGED"))
    assert (world.on_hand(), world.on_hand(status="DAMAGED")) == (5, 1)
    assert selectors.ledger_mismatches() == []


def test_the_item_is_locked_after_its_first_posting(world):
    world.receive()
    with pytest.raises(UnprocessableError) as error:
        md.update_item(world.actor, world.item, {"base_uom": world.box.pk})
    assert error.value.code == "locked_after_movements"


def test_events_are_published_after_commit(world, django_capture_on_commit_callbacks):
    seen = []
    events.subscribe("inventory.posted", lambda **payload: seen.append(payload))
    with django_capture_on_commit_callbacks(execute=True):
        txn = world.receive().transaction
        assert seen == []  # not before the commit
    assert {"organization_id": world.org.pk, "transaction_id": txn.pk} in seen


# ---------------------------------------------------------------- insufficient stock
def test_insufficient_stock_is_422_and_nothing_is_written(world):
    world.receive(3)
    before = world.counts()
    with pytest.raises(UnprocessableError) as error:
        world.post(
            "ISSUE", world.line(1, source=world.a), world.line(1, item=world.other, source=world.a)
        )  # the second item has no stock
    assert error.value.status_code == 422 and error.value.code == "insufficient_stock"
    assert [d["field"] for d in error.value.details] == ["lines[1]"]
    assert world.counts() == before and world.on_hand() == 3
    world.other.refresh_from_db()
    assert not world.other.has_movements


def test_two_lines_of_one_balance_are_added_up(world):
    world.receive(5)
    with pytest.raises(UnprocessableError) as error:
        world.post("ISSUE", world.line(3, source=world.a), world.line(3, source=world.a))
    assert error.value.code == "insufficient_stock" and world.on_hand() == 5


def test_reserved_stock_cannot_be_issued(world):
    world.receive(5)
    InventoryBalance.objects.filter(organization=world.org).update(reserved=4)  # FUTURE(6.5): the reservation service
    world.allow_negative()
    with pytest.raises(UnprocessableError) as error:
        world.issue(2)
    assert error.value.code == "insufficient_stock"
    world.issue(1)


# ---------------------------------------------------------------- negative stock
def test_negative_stock_only_when_the_warehouse_allows_it(world):
    with pytest.raises(UnprocessableError):
        world.issue(2)
    world.allow_negative()
    result = world.issue(2)
    assert world.on_hand() == -2 and result.warnings == ("negative_stock",)
    assert AuditLog.objects.filter(action="inventory.transaction.negative_stock").count() == 1

    world.allow_negative(False)
    world.receive(1)  # still below zero: stock coming back is never blocked
    assert world.on_hand() == -1
    with pytest.raises(UnprocessableError):
        world.issue(1)
    world.receive(3)
    assert InventoryBalance.objects.get(organization=world.org).allow_negative is False
    assert selectors.ledger_mismatches() == []


def test_a_serialized_item_never_goes_negative(world):
    camera = world.new_item("Camera", tracking_mode="SERIALIZED")
    world.allow_negative()
    with pytest.raises(ValidationFailed):  # no line without saying which unit
        world.post("ISSUE", world.line(1, item=camera, source=world.a))
    unit = world.receive(1, item=camera).transaction.lines.get().unit_id
    gone = world.line(1, item=camera, source=world.a, unit_id=unit)
    world.post("ISSUE", gone)
    with pytest.raises(UnprocessableError) as error:
        world.post("ISSUE", gone)
    assert error.value.code == "insufficient_stock"


@pytest.mark.parametrize(
    "bad",
    [
        {"unit_cost": Decimal("0.1234567")},  # more than the column keeps: a replay would not match
        {"unit_cost": Decimal("NaN")},
        {"qty": "many"},
    ],
)
def test_a_cost_or_quantity_that_cannot_be_stored_is_400(world, bad):
    line = replace(world.line(5, target=world.a), **bad)
    with pytest.raises(ValidationFailed):
        world.post("RECEIPT", line)
    assert not InventoryMovement.objects.exists()


# ---------------------------------------------------------------- idempotency
def test_the_same_key_replays_without_writing(world):
    key = str(uuid.uuid4())
    first = world.receive(5, key=key)
    before = world.counts()
    again = world.receive(Decimal("5.000000"), key=key)
    assert again.replayed and again.transaction.pk == first.transaction.pk
    assert world.counts() == before and world.on_hand() == 5


def test_the_same_key_with_another_request_is_409(world):
    key = str(uuid.uuid4())
    world.receive(5, key=key)
    with pytest.raises(IdempotencyConflict):
        world.receive(6, key=key)
    assert world.on_hand() == 5


def test_a_refused_request_does_not_use_up_its_key(world):
    key = str(uuid.uuid4())
    with pytest.raises(UnprocessableError):
        world.issue(1, key=key)
    world.receive(1)
    assert not world.issue(1, key=key).replayed


def test_a_key_is_required(world):
    with pytest.raises(ValidationFailed):
        posting.post_transaction(world.request("RECEIPT", world.line(target=world.a)), world.actor, " ")


# ---------------------------------------------------------------- refusals
@pytest.mark.parametrize(
    "build",
    [
        lambda w: w.request("RECEIPT"),
        lambda w: w.request("REVERSAL", w.line(target=w.a)),
        lambda w: w.request("RECEIPT", w.line(source=w.a)),
        lambda w: w.request("ISSUE", w.line(target=w.a)),
        lambda w: w.request("ISSUE", w.line(source=w.a), counterparty_id=None),
        lambda w: w.request("ADJUSTMENT", w.line(target=w.a)),
        lambda w: w.request("ADJUSTMENT", w.line(target=w.a), reason_code="NOPE"),
        lambda w: w.request("ADJUSTMENT", w.line(target=w.a), reason_code="THEFT"),
        lambda w: w.request("STATUS_CHANGE", w.line(source=w.a, target=w.b, to_status="DAMAGED")),
        lambda w: w.request("STATUS_CHANGE", w.line(source=w.a, target=w.a)),
        lambda w: w.request("RECEIPT", w.line(0, target=w.a)),
        lambda w: w.request("RECEIPT", w.line("1.5", target=w.a)),
        lambda w: w.request("RECEIPT", w.line("0.0000001", target=w.a)),
        lambda w: w.request("RECEIPT", w.line(target=w.a, unit_cost=Decimal("-1"))),
    ],
)
def test_badly_formed_requests_are_400_and_write_nothing(world, build):
    with pytest.raises(ValidationFailed):
        posting.post_transaction(build(world), world.actor, str(uuid.uuid4()))
    assert world.counts() == (0, 0, 0, 0)


def test_an_adjustment_with_a_fitting_reason_posts(world):
    world.post("ADJUSTMENT", world.line(3, target=world.a), reason_code="FOUND")
    world.post("ADJUSTMENT", world.line(1, source=world.a), reason_code="THEFT")
    assert world.on_hand() == 2


def test_only_available_stock_is_issued(world):
    world.post("RECEIPT", world.line(2, target=world.a, to_status="DAMAGED"))
    with pytest.raises(UnprocessableError) as error:
        world.post("ISSUE", world.line(1, source=world.a, from_status="DAMAGED"))
    assert error.value.code == "status_not_issuable"


def test_a_blocked_place_refuses(world):
    wh.set_location_status(world.actor, world.a, "BLOCKED")
    with pytest.raises(UnprocessableError) as error:
        world.receive()
    assert error.value.code == "location_not_postable" and world.counts() == (0, 0, 0, 0)


def test_an_item_the_warehouse_may_not_hold_or_a_deactivated_one_is_refused(world):
    wh.create_item_policy(world.actor, world.warehouse, {"item": world.item.pk, "is_allowed": False})
    with pytest.raises(UnprocessableError) as error:
        world.receive()
    assert error.value.code == "item_not_allowed"
    md.set_item_active(world.actor, world.other, False)
    with pytest.raises(UnprocessableError) as error:
        world.receive(item=world.other)
    assert error.value.code == "item_inactive"


def test_capacity_soft_warns_and_hard_refuses(world):
    place = wh.create_location(
        world.actor, world.warehouse, {"code": "C", "capacity_qty": "10", "capacity_uom": world.each.pk}
    )
    assert world.receive(8, to=place).warnings == ()
    assert world.receive(3, to=place).warnings == ("capacity_exceeded:C",)
    from core.settings_registry import services as settings_services

    settings_services.set_value(world.actor, "inventory.capacity_check", "HARD", organization=world.org)
    with pytest.raises(UnprocessableError) as error:
        world.receive(1, to=place)
    assert error.value.code == "capacity_exceeded" and world.on_hand(place) == 11


def test_another_organizations_things_are_404(world, foreign):
    own = world.request("RECEIPT", world.line(target=world.a))
    attempts = [
        world.request("RECEIPT", world.line(item=foreign.item, target=world.a)),
        world.request("RECEIPT", world.line(target=foreign.a)),
        world.request("RECEIPT", world.line(uom=foreign.each, target=world.a)),
        world.request("RECEIPT", world.line(target=world.a), warehouse_id=foreign.warehouse.pk),
        world.request(
            "RECEIPT",
            posting.PostingLine(
                item_id=world.item.pk, qty=Decimal(1), uom_id=world.each.pk, to_location_id=world.a.pk,
                to_status_id=foreign.statuses["AVAILABLE"].pk,
            ),
        ),
    ]  # fmt: skip
    for request in attempts:
        with pytest.raises(NotFoundError):
            posting.post_transaction(request, world.actor, str(uuid.uuid4()))
    with pytest.raises(ValidationFailed):  # the receiver check of master data: "not found" on the field
        world.post("ISSUE", world.line(source=world.a), counterparty_id=foreign.receiver.pk)
    assert world.counts() == (0, 0, 0, 0) and foreign.counts() == (0, 0, 0, 0)
    posting.post_transaction(own, world.actor, str(uuid.uuid4()))
    assert foreign.counts() == (0, 0, 0, 0)


def test_a_location_of_another_warehouse_only_as_dispatch_destination(world):
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Far"})
    there = wh.create_location(world.actor, far, {"code": "IN"})
    with pytest.raises(ValidationFailed):
        world.receive(to=there)
    world.receive(5)
    world.post("TRANSFER_DISPATCH", world.line(2, source=world.a, target=there, to_status="IN_TRANSIT"))
    movement = InventoryMovement.objects.get(location=there)
    assert movement.warehouse_id == far.pk and world.on_hand(there, status="IN_TRANSIT") == 2


def test_a_place_with_posted_stock_cannot_be_deactivated(world):
    world.receive()
    with pytest.raises(Exception) as error:
        wh.set_location_active(world.actor, world.a, False)
    assert error.value.code == "has_stock"  # type: ignore[attr-defined]


# ---------------------------------------------------------------- reversal
def test_reversal_is_the_exact_opposite_and_links_both_ways(world, django_capture_on_commit_callbacks):
    world.post("RECEIPT", world.line(2, target=world.a, uom=world.box))
    moved = world.post("TRANSFER_DISPATCH", world.line(10, source=world.a, target=world.b)).transaction
    seen = []
    events.subscribe("inventory.reversed", lambda **payload: seen.append(payload["transaction_id"]))
    with django_capture_on_commit_callbacks(execute=True):
        reversal = reverse_transaction(moved, world.actor, "wrong place").transaction
    moved.refresh_from_db()
    assert (moved.state, moved.reversed_by_id, reversal.reverses_id) == ("REVERSED", reversal.pk, moved.pk)
    assert reversal.txn_type == "REVERSAL" and reversal.number.startswith("REV-") and reversal.remarks == "wrong place"
    opposite = sorted((m.location_id, m.status_id, -m.qty_delta) for m in moved.movements.all())
    assert sorted((m.location_id, m.status_id, m.qty_delta) for m in reversal.movements.all()) == opposite
    assert (world.on_hand(), world.on_hand(world.b)) == (24, 0)
    assert seen == [moved.pk] and selectors.ledger_mismatches() == []


def test_a_reversal_is_done_once_and_is_not_itself_reversed(world):
    txn = world.receive().transaction
    reversal = reverse_transaction(txn, world.actor, "mistake").transaction
    for target in (txn, reversal):
        with pytest.raises(InvalidState):
            reverse_transaction(target, world.actor, "again")
    assert InventoryTransaction.objects.for_org(world.org).count() == 2


def test_a_reversal_that_would_go_negative_is_refused_even_where_negative_is_allowed(world):
    txn = world.receive(5).transaction
    world.issue(1)
    world.allow_negative()
    before = world.counts()
    with pytest.raises(UnprocessableError) as error:
        reverse_transaction(txn, world.actor, "mistake")
    assert error.value.code == "insufficient_stock" and world.counts() == before
    txn.refresh_from_db()
    assert txn.state == "POSTED"


def test_a_reversal_ignores_a_policy_made_later_and_needs_a_reason(world):
    world.receive(5)
    issue = world.issue(5).transaction
    wh.create_item_policy(world.actor, world.warehouse, {"item": world.item.pk, "is_allowed": False})
    with pytest.raises(ValidationFailed):
        reverse_transaction(issue, world.actor, "  ")
    reverse_transaction(issue, world.actor, "not collected")
    assert world.on_hand() == 5


# ---------------------------------------------------------------- retry and verification
class _Deadlock(Exception):
    sqlstate = "40P01"


def _deadlocking(times: int, calls: list[int]):
    def work() -> str:
        calls.append(1)
        if len(calls) <= times:
            raise OperationalError("deadlock") from _Deadlock()
        return "done"

    return work


def test_a_deadlock_is_retried_once(db):
    calls: list[int] = []
    assert posting._retrying(_deadlocking(1, calls)) == "done" and len(calls) == 2
    calls = []
    with pytest.raises(OperationalError):
        posting._retrying(_deadlocking(2, calls))
    assert len(calls) == 2


def test_ledger_verify_passes_then_fails_on_a_tampered_balance(world, capsys):
    world.receive(5)
    call_command("ledger_verify")
    assert "Ledger verified" in capsys.readouterr().out
    InventoryBalance.objects.filter(organization=world.org).update(on_hand=7)
    with pytest.raises(CommandError):
        call_command("ledger_verify")
    assert "movements=5.000000 balance=7.000000" in capsys.readouterr().err


def test_a_notification_about_a_transaction_links_to_its_page(world):
    txn = world.receive(1).transaction
    context = events_of_inventory._transaction_context({"organization_id": world.org.pk, "transaction_id": txn.pk})
    assert context is not None and context.link == f"/stock/transactions/{txn.pk}"
