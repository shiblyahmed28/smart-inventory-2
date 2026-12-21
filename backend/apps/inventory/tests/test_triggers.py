"""5.1 acceptance: the database itself refuses to rewrite the ledger (raw SQL, no ORM guards in the way)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from apps.inventory.models import (
    InventoryMovement,
    InventoryTransaction,
    LedgerImmutableError,
    TransactionLine,
    TransactionState,
)

pytestmark = pytest.mark.django_db


def sql(statement: str, *params: Any) -> int:
    with connection.cursor() as cursor:
        cursor.execute(statement, params)
        return cursor.rowcount


def refused(statement: str, *params: Any, match: str) -> None:
    with pytest.raises(DatabaseError, match=match), transaction.atomic():
        sql(statement, *params)


# ------------------------------------------------------------------ movements
def test_raw_update_of_a_movement_fails(posted):
    movement = posted.movements.get()
    refused("UPDATE inventory_inventorymovement SET qty_delta = 99 WHERE id = %s", movement.pk, match="append-only")
    movement.refresh_from_db()
    assert movement.qty_delta == Decimal("5")


def test_raw_delete_of_a_movement_fails(posted):
    movement = posted.movements.get()
    refused("DELETE FROM inventory_inventorymovement WHERE id = %s", movement.pk, match="append-only")
    assert InventoryMovement.objects.filter(pk=movement.pk).exists()


def test_the_orm_refuses_too_before_the_database_is_asked(posted):
    movement = posted.movements.get()
    movement.qty_delta = Decimal("9")
    with pytest.raises(LedgerImmutableError):
        movement.save()
    with pytest.raises(LedgerImmutableError):
        movement.delete()
    with pytest.raises(LedgerImmutableError):
        InventoryMovement.objects.filter(pk=movement.pk).update(qty_delta=1)
    with pytest.raises(LedgerImmutableError):
        InventoryMovement.objects.filter(pk=movement.pk).delete()
    with pytest.raises(LedgerImmutableError):
        InventoryMovement.objects.bulk_update([movement], ["qty_delta"])


def test_a_movement_of_zero_is_refused(posted):
    movement = posted.movements.get()
    movement.pk = None
    movement._state.adding = True
    movement.qty_delta = Decimal("0")
    with pytest.raises(IntegrityError, match="inventory_movement_delta_not_zero"), transaction.atomic():
        movement.save()


# ------------------------------------------------------------------ transactions
def test_raw_update_of_a_posted_transactions_amount_fails(posted):
    refused("UPDATE inventory_inventorytransaction SET total_value = 1 WHERE id = %s", posted.pk, match="immutable")
    posted.refresh_from_db()
    assert posted.total_value == Decimal("50")


@pytest.mark.parametrize(
    "column, value",
    [("remarks", "'edited'"), ("number", "'X-1'"), ("txn_type", "'ISSUE'"), ("reason_code", "'THEFT'")],
)
def test_no_other_column_of_a_posted_transaction_changes(posted, column, value):
    refused(f"UPDATE inventory_inventorytransaction SET {column} = {value} WHERE id = %s", posted.pk, match="immutable")


def posted_reversal(make_draft, original, state=TransactionState.POSTED):
    """A reversal of `original` that is not linked to it yet (the service does both in one step)."""
    row = make_draft("REV-2026-000001", txn_type="REVERSAL", reverses=original)
    row.state = state
    row.posted_at = timezone.now() if state == TransactionState.POSTED else None
    row.save()
    return row


@pytest.mark.parametrize("state", [TransactionState.DRAFT, TransactionState.CANCELLED])
def test_a_reversal_that_was_never_posted_reverses_nothing(make_draft, post, state):
    original = post(make_draft())
    link = posted_reversal(make_draft, original, state)
    refused(
        "UPDATE inventory_inventorytransaction SET state = 'REVERSED', reversed_by_id = %s WHERE id = %s",
        link.pk,
        original.pk,
        match="immutable",
    )


def test_posted_to_reversed_with_the_link_succeeds(make_draft, post, org, warehouse):
    original = post(make_draft())
    reversal = posted_reversal(make_draft, original)
    # (the reversal's own movements are the posting service's business, 5.2)
    changed = sql(
        "UPDATE inventory_inventorytransaction SET state = 'REVERSED', reversed_by_id = %s WHERE id = %s",
        reversal.pk,
        original.pk,
    )
    assert changed == 1
    original.refresh_from_db()
    assert original.state == TransactionState.REVERSED and original.reversed_by_id == reversal.pk


def test_the_orm_can_make_the_same_step(make_draft, post):
    original = post(make_draft())
    reversal = posted_reversal(make_draft, original)
    original.state, original.reversed_by = TransactionState.REVERSED, reversal
    original.save()
    original.refresh_from_db()
    assert original.state == "REVERSED"


def test_the_reversal_step_cannot_carry_another_change(make_draft, post):
    original = post(make_draft())
    reversal = make_draft("REV-2026-000001", txn_type="REVERSAL", reverses=original)
    refused(
        "UPDATE inventory_inventorytransaction SET state = 'REVERSED', reversed_by_id = %s, total_value = 0"
        " WHERE id = %s",
        reversal.pk,
        original.pk,
        match="immutable",
    )


def test_a_reversed_transaction_never_changes_again(make_draft, post):
    original = post(make_draft())
    reversal = posted_reversal(make_draft, original)
    original.state, original.reversed_by = TransactionState.REVERSED, reversal
    original.save()
    refused("UPDATE inventory_inventorytransaction SET remarks = 'x' WHERE id = %s", original.pk, match="immutable")
    refused("UPDATE inventory_inventorytransaction SET state = 'POSTED' WHERE id = %s", original.pk, match="immutable")
    original.remarks = "edited"
    with pytest.raises(LedgerImmutableError):
        original.save()


def test_state_and_reversal_link_agree(make_draft, post, org, warehouse):
    original = post(make_draft())
    refused(
        "UPDATE inventory_inventorytransaction SET state = 'REVERSED' WHERE id = %s", original.pk, match="immutable"
    )
    # The CHECK is the second wall: a row can not be *inserted* as REVERSED without its link (or linked while POSTED).
    base = {"organization": org, "warehouse": warehouse, "txn_type": "RECEIPT", "posted_at": timezone.now()}
    with pytest.raises(IntegrityError, match="inventory_txn_reversed_link"), transaction.atomic():
        InventoryTransaction.objects.create(number="R-1", state="REVERSED", **base)
    with pytest.raises(IntegrityError, match="inventory_txn_reversed_link"), transaction.atomic():
        InventoryTransaction.objects.create(number="R-2", state="POSTED", reversed_by=original, **base)


@pytest.mark.parametrize("txn_type", ["RECEIPT", "REVERSAL"])
def test_the_link_must_be_the_reversal_of_this_transaction(make_draft, post, txn_type):
    original = post(make_draft())
    # a document that does not reverse it: any receipt, or the reversal of something else
    other = post(make_draft("RCV-2026-000090"))
    extra = {"reverses": other} if txn_type == "REVERSAL" else {}
    link = make_draft("REV-2026-000009", txn_type=txn_type, **extra)
    refused(
        "UPDATE inventory_inventorytransaction SET state = 'REVERSED', reversed_by_id = %s WHERE id = %s",
        link.pk,
        original.pk,
        match="immutable",
    )


def test_a_draft_may_be_cancelled_and_a_draft_never_jumps_to_reversed(make_draft):
    draft = make_draft()
    refused(
        "UPDATE inventory_inventorytransaction SET state = 'REVERSED' WHERE id = %s",
        draft.pk,
        match="a draft becomes",
    )
    draft.state = TransactionState.CANCELLED
    draft.save()
    refused("UPDATE inventory_inventorytransaction SET remarks = 'x' WHERE id = %s", draft.pk, match="immutable")


def test_posted_and_reversed_and_cancelled_rows_are_never_deleted(make_draft, post):
    posted = post(make_draft())
    refused("DELETE FROM inventory_inventorytransaction WHERE id = %s", posted.pk, match="can not be deleted")
    with pytest.raises(LedgerImmutableError):
        posted.delete()
    with pytest.raises(LedgerImmutableError):
        InventoryTransaction.objects.filter(pk=posted.pk).delete()
    cancelled = make_draft("RCV-2026-000002")
    cancelled.state = TransactionState.CANCELLED
    cancelled.save()
    refused("DELETE FROM inventory_inventorytransaction WHERE id = %s", cancelled.pk, match="can not be deleted")


def test_a_draft_can_be_deleted_with_its_lines(make_draft):
    draft = make_draft()
    draft.lines.all().delete()
    draft.delete()
    assert not InventoryTransaction.objects.filter(pk=draft.pk).exists()


def test_a_transaction_is_reversed_once(make_draft, post):
    original = post(make_draft())
    make_draft("REV-2026-000001", txn_type="REVERSAL", reverses=original)
    with pytest.raises(IntegrityError, match="inventory_txn_one_reversal"), transaction.atomic():
        make_draft("REV-2026-000002", txn_type="REVERSAL", reverses=original)


def test_reversal_type_and_link_go_together(make_draft, posted):
    with pytest.raises(IntegrityError, match="inventory_txn_reversal_link"), transaction.atomic():
        make_draft("X-1", txn_type="REVERSAL")
    with pytest.raises(IntegrityError, match="inventory_txn_reversal_link"), transaction.atomic():
        make_draft("X-2", txn_type="RECEIPT", reverses=posted)


def test_a_posted_transaction_has_a_time(make_draft):
    draft = make_draft()
    with pytest.raises(IntegrityError, match="inventory_txn_posted_has_time"), transaction.atomic():
        sql("UPDATE inventory_inventorytransaction SET state = 'POSTED' WHERE id = %s", draft.pk)


def test_numbers_are_unique_per_organization(make_draft, org):
    make_draft("RCV-1")
    with pytest.raises(IntegrityError), transaction.atomic():
        make_draft("RCV-1")


# ------------------------------------------------------------------ lines
def test_lines_of_a_posted_transaction_are_frozen(posted, item, uom, org, dims):
    line = posted.lines.get()
    refused("UPDATE inventory_transactionline SET qty = 9 WHERE id = %s", line.pk, match="immutable")
    refused("DELETE FROM inventory_transactionline WHERE id = %s", line.pk, match="immutable")
    line.qty = Decimal("9")
    with pytest.raises(LedgerImmutableError):
        line.save()
    with pytest.raises(LedgerImmutableError):
        TransactionLine.objects.create(
            organization=org, txn=posted, line_no=2, item=item, qty=1, uom=uom, base_qty=1, **dims
        )
    refused(  # past the ORM guard: a raw INSERT is refused by the trigger
        "INSERT INTO inventory_transactionline"
        " (organization_id, txn_id, line_no, item_id, qty, uom_id, base_qty, remarks)"
        " SELECT organization_id, txn_id, 2, item_id, qty, uom_id, base_qty, ''"
        " FROM inventory_transactionline WHERE id = %s",
        line.pk,
        match="immutable",
    )


def test_lines_of_a_draft_can_change(make_draft):
    draft = make_draft()
    line = draft.lines.get()
    line.qty = line.base_qty = Decimal("7")
    line.save()
    line.refresh_from_db()
    assert line.qty == Decimal("7")


def test_a_line_cannot_be_moved_onto_a_posted_transaction(make_draft, post):
    posted = post(make_draft())
    other = make_draft("RCV-2026-000009")
    refused(
        "UPDATE inventory_transactionline SET txn_id = %s WHERE id = %s",
        posted.pk,
        other.lines.get().pk,
        match="immutable",
    )


def test_line_quantities_must_be_positive(make_draft):
    line = make_draft().lines.get()
    for column in ("qty", "base_qty"):
        with pytest.raises(IntegrityError, match="positive"), transaction.atomic():
            sql(f"UPDATE inventory_transactionline SET {column} = 0 WHERE id = %s", line.pk)
        with pytest.raises(IntegrityError, match="positive"), transaction.atomic():
            sql(f"UPDATE inventory_transactionline SET {column} = -1 WHERE id = %s", line.pk)
    with pytest.raises(IntegrityError, match="cost_not_negative"), transaction.atomic():
        sql("UPDATE inventory_transactionline SET unit_cost = -1 WHERE id = %s", line.pk)


def test_two_lines_of_a_document_cannot_share_a_number(make_draft, item, uom, org, dims):
    draft = make_draft()
    with pytest.raises(IntegrityError, match="inventory_line_txn_no_uniq"), transaction.atomic():
        TransactionLine.objects.create(
            organization=org, txn=draft, line_no=1, item=item, qty=1, uom=uom, base_qty=1, **dims
        )


def test_the_migration_is_reversible():
    from django.core.management import call_command

    def triggers() -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_trigger WHERE tgname IN "
                "('inventory_line_guard', 'inventory_transaction_guard', 'inventory_movement_prevent_mutation')"
            )
            row = cursor.fetchone()
            assert row is not None
            return int(row[0])

    assert triggers() == 3
    call_command("migrate", "inventory", "0001", verbosity=0)
    assert triggers() == 0
    call_command("migrate", "inventory", verbosity=0)
    assert triggers() == 3
