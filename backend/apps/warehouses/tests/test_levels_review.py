"""Re-review of phase 4 (N1, N2, S2): the first levels, a lost race on saving, and one rule for "in use"."""

from __future__ import annotations

import pytest
from django.db import IntegrityError

from apps.warehouses import selectors
from apps.warehouses import services as wh
from apps.warehouses.models import LocationLevel
from core.common.exceptions import ConflictError

pytestmark = pytest.mark.django_db


def test_creating_the_default_levels_takes_the_levels_lock_exclusively_and_only_when_they_are_missing(org, monkeypatch):
    taken: list[bool] = []
    real = wh._lock_levels

    def spy(organization_id, *, exclusive=False):
        taken.append(exclusive)
        real(organization_id, exclusive=exclusive)

    monkeypatch.setattr(wh, "_lock_levels", spy)
    wh.ensure_default_levels(org)  # none yet: made under the exclusive lock
    assert taken == [True] and LocationLevel.objects.filter(organization=org).count() == 5
    wh.ensure_default_levels(org)  # present: nothing to do, no lock
    assert taken == [True]


def test_a_lost_race_on_saving_levels_is_a_409_not_a_server_error(actor, org, monkeypatch):
    wh.ensure_default_levels(org)

    def refuse(*args, **kwargs):
        raise IntegrityError("duplicate key value violates unique constraint uniq_location_level_depth")

    monkeypatch.setattr(LocationLevel.objects, "create", refuse)
    with pytest.raises(ConflictError) as exc:
        wh.set_levels(actor, org, None, [{"name_en": n} for n in ("Zone", "Aisle", "Rack", "Shelf", "Bin", "Box")])
    assert exc.value.code == "levels_changed"


def test_one_rule_says_how_deep_the_places_are_where_a_set_of_levels_applies(actor, org, make_warehouse, make_location):
    plain, own = make_warehouse("WH-1"), make_warehouse("WH-2")
    make_location(plain, "A")
    parent = None
    for number in range(1, 5):
        parent = make_location(own, f"D{number}", parent)
    wh.set_levels(actor, org, own, [{"name_en": f"L{n}"} for n in range(1, 5)])
    assert selectors.levels_depth_in_use(org, own) == 4  # that warehouse's own places
    assert selectors.levels_depth_in_use(org, None) == 1  # the organization's set serves only WH-1
    assert selectors.levels_depth_in_use(org, None, reachable={own.pk}) == 0  # a caller who reaches only WH-2
    assert selectors.levels_depth_in_use(org, None, reachable={plain.pk, own.pk}) == 1
