"""Random sequences of receipts, issues, moves and reversals: whatever is accepted or refused, the movements add up to
the balances, reserved never exceeds on hand, nothing goes below zero, and the service agrees with a plain model."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase

from apps.inventory import selectors
from apps.inventory.models import InventoryBalance, ItemValuation
from apps.inventory.services import reservations
from apps.inventory.services.posting import reverse_transaction
from core.accounts.models import User
from core.common.exceptions import InvalidState, UnprocessableError
from core.organizations.tests.factories import make_member, make_org

from .world import World, build_world

step = st.tuples(
    st.sampled_from(["receive", "issue", "move", "reverse", "reserve"]),
    st.integers(min_value=0, max_value=1),  # which item
    st.integers(min_value=0, max_value=1),  # which place
    st.integers(min_value=1, max_value=9),  # quantity, or which earlier transaction
)


class LedgerProperties(TestCase):
    world: World

    @classmethod
    def setUpTestData(cls):
        owner = User.objects.create(keycloak_sub="prop", username="prop", is_super_admin=True)
        organization = make_org("ORG-P")
        make_member(owner, organization)
        cls.world = build_world(owner, organization)

    @settings(max_examples=120, deadline=None, database=None, derandomize=True)
    @given(
        st.lists(step, min_size=1, max_size=8),
        st.sampled_from(["WEIGHTED_AVERAGE", "FIFO"]),
        st.sampled_from(["ORGANIZATION", "WAREHOUSE"]),
    )
    def test_the_ledger_and_the_balances_always_agree(self, steps, method, scope):
        world = self.world
        world.use(method, scope=scope)
        items, places = (world.item, world.other), (world.a, world.b)
        stock: Counter[tuple[int, int]] = Counter()  # (place, item) -> on hand, the model
        reserved: Counter[tuple[int, int]] = Counter()
        done: list = []  # (transaction, {(place, item): change})
        reversed_: set = set()

        def free(changes) -> bool:
            return all(change > 0 or stock[key] + change >= reserved[key] for key, change in changes.items())

        for kind, i, p, n in steps:
            item, place, other = items[i], places[p], places[1 - p]
            if kind == "reserve":  # holds that much more, through the reservation service
                key = (p, i)
                amount = min(n, stock[key] - reserved[key])
                if amount > 0:
                    hold = reservations.Hold(place.pk, item.pk, Decimal(amount))
                    reservations.reserve(world.actor, world.org, [hold])
                    reserved[key] += amount
                continue
            if kind == "reverse":
                if not done:
                    continue
                index = n % len(done)
                txn, changes = done[index]
                opposite = {key: -change for key, change in changes.items()}
                expected = index not in reversed_ and free(opposite)
                try:
                    txn.refresh_from_db()
                    reverse_transaction(txn, world.actor, "undo")
                except (UnprocessableError, InvalidState) as error:
                    # FIFO also refuses a receipt whose stock has been used, even where other stock remains
                    assert not expected or (method == "FIFO" and error.code == "cost_layer_consumed")
                else:
                    assert expected
                    reversed_.add(index)
                    stock.update(opposite)
                continue
            changes = {
                "receive": {(p, i): n},
                "issue": {(p, i): -n},
                "move": {(p, i): -n, (1 - p, i): n},
            }[kind]
            try:
                if kind == "receive":
                    result = world.post("RECEIPT", world.line(n, item=item, target=place, unit_cost=Decimal(n)))
                elif kind == "issue":
                    result = world.issue(n, item=item, frm=place)
                else:
                    result = world.post("TRANSFER_DISPATCH", world.line(n, item=item, source=place, target=other))
            except UnprocessableError as error:
                assert error.code == "insufficient_stock" and not free(changes)
            else:
                assert free(changes)
                stock.update(changes)  # Counter.update adds, negatives included
                done.append((result.transaction, changes))

        assert selectors.ledger_mismatches() == []
        assert all(row.value >= 0 for row in ItemValuation.objects.for_org(world.org))
        for row in InventoryBalance.objects.for_org(world.org):
            key = (places.index(next(x for x in places if x.pk == row.location_id)), int(row.item_id == items[1].pk))
            assert row.on_hand == stock[key] >= 0
            assert 0 <= row.reserved == reserved[key] <= row.on_hand
