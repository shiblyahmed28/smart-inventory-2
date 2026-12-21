"""Two people changing the same warehouse tree at once (4.1). Each worker has its own connection and transaction."""

from __future__ import annotations

import threading

import pytest
from django.db import connection

from apps.warehouses import services as wh
from apps.warehouses.models import Location
from core.common.exceptions import ApiError
from core.organizations.tests.factories import make_member, make_org

pytestmark = pytest.mark.django_db(transaction=True)


def run_together(*calls):
    """Run each callable in its own thread, started together. Returns (results, errors) in the order given."""
    barrier = threading.Barrier(len(calls))
    results: list = [None] * len(calls)
    errors: list = [None] * len(calls)

    def work(index: int, call) -> None:
        try:
            barrier.wait(timeout=30)
            results[index] = call()
        except BaseException as exc:  # reported to the test
            errors[index] = exc
        finally:
            connection.close()

    threads = [threading.Thread(target=work, args=(i, c)) for i, c in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return results, errors


def test_two_opposite_moves_never_make_a_loop(user_factory):
    owner = user_factory(username="owner", is_super_admin=True)
    organization = make_org("ORG-C")
    make_member(owner, organization)
    warehouse = wh.create_warehouse(owner, organization, {"code": "WH-A", "name_en": "Store"})
    a = wh.create_location(owner, warehouse, {"code": "A"})
    b = wh.create_location(owner, warehouse, {"code": "B"})

    _, errors = run_together(
        lambda: wh.move_location(owner, a, b.pk),  # A under B
        lambda: wh.move_location(owner, b, a.pk),  # B under A
    )

    failed = [e for e in errors if e is not None]
    assert len(failed) == 1 and isinstance(failed[0], ApiError), errors  # exactly one lost, cleanly (a cycle)
    assert failed[0].details[0]["code"] == "cycle"
    rows = {r.code: r for r in Location.objects.filter(warehouse=warehouse).exclude(system_type__gt="")}
    assert (rows["A"].parent_id is None) != (rows["B"].parent_id is None)  # one is still the root
    root = rows["A"] if rows["A"].parent_id is None else rows["B"]
    child = rows["B"] if root is rows["A"] else rows["A"]
    assert child.parent_id == root.pk and child.full_code == f"{root.code}-{child.code}"


def test_two_creations_of_the_same_code_make_one_row_and_one_conflict(user_factory):
    owner = user_factory(username="owner2", is_super_admin=True)
    organization = make_org("ORG-D")
    make_member(owner, organization)
    warehouse = wh.create_warehouse(owner, organization, {"code": "WH-A", "name_en": "Store"})

    _, errors = run_together(*[lambda: wh.create_location(owner, warehouse, {"code": "A"}) for _ in range(4)])

    failed = [e for e in errors if e is not None]
    assert len(failed) == 3 and all(getattr(e, "code", "") == "duplicate_code" for e in failed), errors
    assert Location.objects.filter(warehouse=warehouse, full_code="A").count() == 1


def test_a_bulk_call_and_a_single_create_of_the_same_code(user_factory):
    owner = user_factory(username="owner3", is_super_admin=True)
    organization = make_org("ORG-E")
    make_member(owner, organization)
    warehouse = wh.create_warehouse(owner, organization, {"code": "WH-A", "name_en": "Store"})

    _, errors = run_together(
        lambda: wh.bulk_create_locations(
            owner, warehouse, parent_id=None, levels=[{"prefix": "R", "start": 1, "end": 20}]
        ),
        lambda: wh.create_location(owner, warehouse, {"code": "R7"}),
    )

    assert sum(e is not None for e in errors) <= 1
    assert Location.objects.filter(warehouse=warehouse, full_code="R7").count() == 1  # never two
    if errors[0] is not None:  # the bulk lost: all or nothing
        assert not Location.objects.filter(warehouse=warehouse, code__regex=r"^R(1|2|20)$").exists()


# ---------------------------------------------------------------- review of phase 4 (S2, S3)
def _owner_and_warehouse(user_factory, username: str, org_code: str):
    owner = user_factory(username=username, is_super_admin=True)
    organization = make_org(org_code)
    make_member(owner, organization)
    warehouse = wh.create_warehouse(owner, organization, {"code": "WH-A", "name_en": "Store"})
    return owner, organization, warehouse


def _assert_tree_is_consistent(warehouse) -> None:
    """Every place: its path and full code are its parent's plus its own, so a move and a create never left a child
    with the old path or code of a subtree that moved."""
    rows = {r.pk: r for r in Location.objects.filter(warehouse=warehouse)}
    for row in rows.values():
        parent = rows[row.parent_id] if row.parent_id else None
        assert row.path == f"{parent.path if parent else '/'}{row.pk}/", row.full_code
        assert row.full_code == (f"{parent.full_code}-{row.code}" if parent else row.code), row.full_code


def test_two_saves_of_the_organizations_levels_never_give_a_server_error(user_factory):
    owner, organization, _ = _owner_and_warehouse(user_factory, "levels1", "ORG-L1")
    six = [{"name_en": n} for n in ("Zone", "Aisle", "Rack", "Shelf", "Bin", "Box")]

    _, errors = run_together(*[lambda: wh.set_levels(owner, organization, None, six) for _ in range(4)])

    assert all(e is None or isinstance(e, ApiError) for e in errors), errors  # never a raw IntegrityError (a 500)
    assert [r.depth for r in wh.selectors.level_rows(organization)] == [1, 2, 3, 4, 5, 6]


def _race_a_new_child_against_dropping_its_level(user_factory, tag: str) -> None:
    owner, organization, warehouse = _owner_and_warehouse(user_factory, f"levels2-{tag}", f"ORG-L2{tag}")
    parent = None
    for number in range(1, 5):  # four deep; the fifth level (Bin) is still unused
        parent = wh.create_location(owner, warehouse, {"code": f"P{number}", "parent": parent.pk if parent else None})
    assert parent is not None
    four = [{"name_en": n} for n in ("Zone", "Aisle", "Rack", "Shelf")]
    parent_id = parent.pk

    _, errors = run_together(
        lambda: wh.create_location(owner, warehouse, {"code": "BIN", "parent": parent_id}),  # depth 5
        lambda: wh.set_levels(owner, organization, None, four),  # drops level 5
    )

    assert all(e is None or isinstance(e, ApiError) for e in errors), errors
    made = Location.objects.filter(warehouse=warehouse, code="BIN").exists()
    levels = len(wh.selectors.level_rows(organization))
    assert not (made and levels == 4), "a place exists at a depth that has no level"
    assert made or levels == 4  # one of the two lost cleanly, not both


def test_a_level_cannot_be_dropped_while_a_place_is_made_at_that_depth(user_factory):
    for attempt in range(3):  # a race: repeat so that either order is likely to be seen
        _race_a_new_child_against_dropping_its_level(user_factory, str(attempt))


def _race_a_new_child_against_a_move_of_its_ancestor(user_factory, tag: str) -> None:
    owner, _, warehouse = _owner_and_warehouse(user_factory, f"cm-{tag}", f"ORG-CM{tag}")
    a = wh.create_location(owner, warehouse, {"code": "A"})
    b = wh.create_location(owner, warehouse, {"code": "B", "parent": a.pk})
    c = wh.create_location(owner, warehouse, {"code": "C"})
    b_id, c_id = b.pk, c.pk

    _, errors = run_together(
        lambda: wh.move_location(owner, a, c_id),  # A (with B) goes under C
        lambda: wh.create_location(owner, warehouse, {"code": "NEW", "parent": b_id}),  # a child of B
    )

    assert all(e is None or isinstance(e, ApiError) for e in errors), errors
    _assert_tree_is_consistent(warehouse)


def test_a_create_inside_a_subtree_that_moves_gets_the_new_path_and_code(user_factory):
    for attempt in range(3):
        _race_a_new_child_against_a_move_of_its_ancestor(user_factory, str(attempt))


# ---------------------------------------------------------------- re-review of phase 4 (S1, N1, N6)
def test_callers_that_take_their_warehouse_locks_through_the_helper_never_deadlock(user_factory):
    """Two long transactions (imports) that need warehouses A and B in opposite orders. Locking them one by one in the
    order of the file deadlocks; `lock_warehouses` takes them in the order of their ids, whatever the order given."""
    import time

    from django.db import transaction

    owner, _, a = _owner_and_warehouse(user_factory, "lock1", "ORG-K1")
    b = wh.create_warehouse(owner, a.organization, {"code": "WH-B", "name_en": "Second"})

    def one_by_one(first, second):
        def work():
            with transaction.atomic():
                wh.create_location(owner, first, {"code": "X"})  # takes the warehouse row
                time.sleep(0.3)
                wh.create_location(owner, second, {"code": "X"})

        return work

    _, errors = run_together(one_by_one(a, b), one_by_one(b, a))
    assert any(e is not None and "deadlock" in str(e) for e in errors), errors  # the control: this is the hazard

    def through_the_helper(first, second, code):
        def work():
            with transaction.atomic():
                wh.lock_warehouses([first.pk, second.pk])
                time.sleep(0.3)
                wh.create_location(owner, first, {"code": code})
                wh.create_location(owner, second, {"code": code})

        return work

    _, errors = run_together(through_the_helper(a, b, "Y"), through_the_helper(b, a, "Z"))
    assert errors == [None, None], errors
    assert Location.objects.filter(code__in=["Y", "Z"]).count() == 4  # both callers made a place in each warehouse


def _move_while_the_parent_is_deactivated(user_factory, attempt):
    owner, _, warehouse = _owner_and_warehouse(user_factory, f"par-{attempt}", f"ORG-P{attempt}")
    parent = wh.create_location(owner, warehouse, {"code": "P"})
    child = wh.create_location(owner, warehouse, {"code": "C"})
    parent_id = parent.pk
    _, errors = run_together(
        lambda: wh.move_location(owner, child, parent_id),
        lambda: wh.set_location_active(owner, Location.objects.get(pk=parent_id), False),
    )
    return parent_id, errors


def test_a_parent_that_is_deactivated_while_a_child_moves_under_it_never_ends_with_an_active_child(user_factory):
    for attempt in range(3):
        parent_id, errors = _move_while_the_parent_is_deactivated(user_factory, attempt)
        assert all(e is None or isinstance(e, ApiError) for e in errors), errors
        parent_now = Location.objects.get(pk=parent_id)
        under = Location.objects.filter(parent_id=parent_id, is_active=True).exists()
        assert not (not parent_now.is_active and under), "an active place is left under a deactivated parent"
