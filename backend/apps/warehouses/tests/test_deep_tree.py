"""The deepest tree the product allows: ten levels (review of phase 4, B1).

A location's `path` is `/<uuid>/…/`, 1 + 37 characters a level, so 371 at depth 10. It was a 300-character column, and a
place at depth 9 or 10 raised an uncaught `DataError` (a 500) in create, move and bulk creation."""

from __future__ import annotations

import pytest

from apps.warehouses import services as wh
from apps.warehouses.models import Location


def url(route: str) -> str:
    return f"/api/v1/{route}/"


TEN = [{"name_en": f"Level {n}"} for n in range(1, 11)]


@pytest.fixture
def ten_levels(actor, org):
    wh.set_levels(actor, org, None, TEN)


def chain(make_location, warehouse, length, start=1, parent=None):
    for number in range(start, start + length):
        parent = make_location(warehouse, f"D{number}", parent)
    return parent


def test_a_place_can_be_made_at_every_depth_down_to_ten(ten_levels, warehouse, make_location):
    deepest = chain(make_location, warehouse, 10)
    assert deepest.depth == 10
    assert len(deepest.path) == 1 + 37 * 10  # 371: more than the old 300
    assert Location.objects.get(pk=deepest.pk).path == deepest.path  # it was stored whole
    assert deepest.full_code == "-".join(f"D{n}" for n in range(1, 11))


def test_bulk_creation_reaches_depth_ten(actor, ten_levels, warehouse):
    result = wh.bulk_create_locations(actor, warehouse, parent_id=None, levels=[{"codes": ["A"]}] * 10)
    assert len(result.created) == 10
    deepest = max(result.created, key=lambda row: row.depth)
    assert deepest.depth == 10 and len(Location.objects.get(pk=deepest.pk).path) == 371


def test_a_move_can_make_a_subtree_reach_depth_ten(actor, ten_levels, warehouse, make_location):
    top = chain(make_location, warehouse, 3)  # D1 > D2 > D3
    other = chain(make_location, warehouse, 7, start=11)  # D11 > … > D17, seven levels, at the top
    root = Location.objects.get(warehouse=warehouse, code="D11")
    moved = wh.move_location(actor, root, top.pk)
    assert moved.parent_id == top.pk
    deepest = Location.objects.get(pk=other.pk)
    assert deepest.depth == 10 and len(deepest.path) == 371
    assert deepest.full_code.startswith("D1-D2-D3-D11-")


def test_the_api_answers_201_at_depth_ten_and_a_clear_400_below_it(two_orgs, ten_levels, warehouse, make_location):
    deepest = chain(make_location, warehouse, 10)
    client = two_orgs.a.client
    res = client.post(
        url("locations"),
        {"warehouse": str(warehouse.pk), "parent": str(deepest.parent_id), "code": "SIDE"},
        format="json",
    )
    assert res.status_code == 201, res.content  # a sibling of the deepest place is still depth 10
    res = client.post(
        url("locations"),
        {"warehouse": str(warehouse.pk), "parent": str(deepest.pk), "code": "TOO"},
        format="json",
    )
    assert res.status_code == 400 and res.json()["error"]["details"][0]["code"] == "too_deep"
