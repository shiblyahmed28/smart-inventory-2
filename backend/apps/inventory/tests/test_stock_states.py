"""CR-102: the six stock states. Each is produced and released by a document, and together they are the on hand."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase

from apps.inventory import report_selectors, selectors
from apps.inventory.models import InventoryStatus
from apps.inventory.services import reservations, transfers
from apps.inventory.services.documents import status_change
from core.accounts.models import User
from core.common.exceptions import UnprocessableError
from core.organizations.tests.factories import make_member, make_org

from .test_stock_corrections import inspect, line, make, post, returned, status
from .test_transfers import build_road, draft, key, receive
from .world import World, build_world

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def states(world, warehouse=None) -> dict[str, Decimal]:
    """The six quantities of the item in one warehouse; only those that are not zero."""
    filters = {"warehouse": (warehouse or world.warehouse).pk, "item": world.item.pk}
    totals = selectors.stock_totals(selectors.stock_balances(world.org, None, filters), None)
    assert sum(totals.states.values()) == totals.on_hand
    return {name: qty for name, qty in totals.states.items() if qty}


def change(world, qty, before: str, after: str) -> None:
    wanted = line(world, qty, status_id=status(world, before), to_status_id=status(world, after))
    post(status_change, world, make(status_change, world, wanted, reason_code="COUNT_CORRECTION"))


@pytest.mark.parametrize(("held_as", "state"), [("QUALITY_INSPECTION", "quality_inspection"), ("DAMAGED", "blocked")])
def test_a_status_change_produces_and_releases_the_state(world, held_as, state):
    world.receive(10)
    change(world, 4, "AVAILABLE", held_as)
    assert states(world) == {"unrestricted": 6, state: 4}
    with pytest.raises(UnprocessableError):
        world.issue(7)
    change(world, 4, held_as, "AVAILABLE")
    assert states(world) == {"unrestricted": 10}


def test_a_return_produces_returns_and_inspection_releases_it(world):
    document = returned(world, 5)
    assert states(world) == {"returns": 5}
    inspect(world, document, "AVAILABLE")
    assert states(world) == {"unrestricted": 5}


def test_a_transfer_reserves_then_moves_through_in_transfer(world):
    world.receive(20)
    road = build_road(world)
    transfer = draft(road, 8)
    transfers.approve(world.actor, world.org, transfer.pk)
    assert states(world) == {"unrestricted": 12, "reserved": 8}
    transfers.cancel(world.actor, world.org, transfer.pk)
    assert states(world) == {"unrestricted": 20}

    transfer, _ = transfers.dispatch(world.actor, world.org, draft(road, 8).pk, key())
    assert states(world) == {"unrestricted": 12}
    assert states(world, road.far) == {"in_transfer": 8}
    receive(road, transfer)
    assert states(world, road.far) == {"unrestricted": 8}


def test_the_enquiry_and_the_report_count_only_unrestricted_as_available(world):
    world.receive(10)
    change(world, 3, "AVAILABLE", "DAMAGED")
    rows = selectors.stock_rows(selectors.stock_balances(world.org, None, {}))
    found = {r["status__code"]: (r["state_unrestricted"], r["state_blocked"]) for r in rows}
    assert found == {"AVAILABLE": (7, 0), "DAMAGED": (0, 3)}
    report = report_selectors.stock_balance(world.org, [world.warehouse.pk], {}, combined=False).get()
    assert (report["available"], report["state_blocked"], report["on_hand_sum"]) == (7, 3, 10)


def test_the_stock_api_returns_the_six_quantities(two_orgs, world):
    world.receive(10)
    change(world, 3, "AVAILABLE", "QUALITY_INSPECTION")
    body = two_orgs.a.client.get("/api/v1/stock/").json()
    assert {k: Decimal(v) for k, v in body["totals"]["states"].items()} == {
        "unrestricted": 7, "reserved": 0, "quality_inspection": 3, "blocked": 0, "returns": 0, "in_transfer": 0,
    }  # fmt: skip
    assert Decimal(body["totals"]["available"]) == 7
    held = next(r for r in body["results"] if r["status_code"] == "QUALITY_INSPECTION")
    assert (Decimal(held["available"]), Decimal(held["quality_inspection"])) == (0, 3)
    assert two_orgs.b.client.get("/api/v1/stock/").json()["results"] == []


def test_an_organizations_own_status_is_always_in_a_state_if_it_is_stock(world):
    make_one = InventoryStatus.objects.create
    held = make_one(organization=world.org, code="HELD", name_en="Held")
    good = make_one(organization=world.org, code="GOOD", name_en="Good", available_for_issue=True)
    gone = make_one(organization=world.org, code="GONE", name_en="Gone", counts_as_stock=False)
    assert (held.stock_state, good.stock_state, gone.stock_state) == ("BLOCKED", "UNRESTRICTED", "")


step = st.tuples(
    st.sampled_from(["receive", "change", "reserve"]),
    st.sampled_from(["AVAILABLE", "DAMAGED", "QUALITY_INSPECTION", "RETURNED"]),
    st.sampled_from(["AVAILABLE", "DAMAGED", "QUALITY_INSPECTION", "RETURNED"]),
    st.integers(min_value=1, max_value=9),
)


class StateProperties(TestCase):
    world: World

    @classmethod
    def setUpTestData(cls):
        owner = User.objects.create(keycloak_sub="states", username="states", is_super_admin=True)
        organization = make_org("ORG-S")
        make_member(owner, organization)
        cls.world = build_world(owner, organization)

    @settings(max_examples=60, deadline=None, database=None, derandomize=True)
    @given(st.lists(step, min_size=1, max_size=8))
    def test_the_states_always_add_up_to_on_hand(self, steps):
        world = self.world
        received = 0
        for kind, before, after, n in steps:
            try:
                if kind == "receive":
                    world.post("RECEIPT", world.line(n, target=world.a, to_status=before), key=str(uuid.uuid4()))
                    received += n
                elif kind == "reserve":
                    reservations.reserve(world.actor, world.org, [reservations.Hold(world.a.pk, world.item.pk, D(n))])
                elif before != after:
                    world.post(
                        "STATUS_CHANGE",
                        world.line(n, source=world.a, target=world.a, from_status=before, to_status=after),
                    )
            except UnprocessableError as error:
                assert error.code == "insufficient_stock"
        totals = selectors.stock_totals(selectors.stock_balances(world.org, None, {}), None)
        assert sum(totals.states.values()) == totals.on_hand == received
        assert all(qty >= 0 for qty in totals.states.values())
