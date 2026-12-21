"""Valuation strategies of the posting service (5.3, D-007, D-057). Not a second engine: only
`services/posting.py` calls this, inside its transaction, and it writes nothing but the valuation tables.

A *pool* (`ItemValuation`) is what one average or one FIFO queue runs over: the item, per warehouse when the setting
`valuation.average_scope` is WAREHOUSE, and under SPECIFIC per lot / unit. The money of a movement comes from its
pool, so what leaves a pool is exactly what the movements say and the pool is never below zero.

* Weighted average (and SPECIFIC): stock leaves at `value / qty` of its pool; the last unit takes the remainder.
* FIFO: stock leaves from the oldest `CostLayer` first; what was taken is recorded, so a reversal puts it back.
* Negative stock: units issued beyond the pool leave at zero, and the incoming units that later cover them carry none.
* A move inside one pool (another shelf, another status) carries its cost but changes neither the pool nor a layer.

# FUTURE(TBD): landed cost and revaluation (a documented procedure, out of scope; no sub-phase has it yet).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import F, Q

from apps.masterdata.models import Item
from core.accounts.models import User
from core.common.exceptions import UnprocessableError, ValidationFailed
from core.organizations.models import Organization, ValuationMethod
from core.settings_registry import selectors as settings_selectors

from ..models import CostLayer, CostLayerConsumption, InventoryMovement, InventoryTransaction, ItemValuation

SCOPE_SETTING = "valuation.average_scope"
ZERO = Decimal(0)
STEP = Decimal("0.000001")
MONEY_LIMIT = Decimal(10) ** 14  # NUMERIC(20,6)

# (item, warehouse, lot, unit); None where the pool does not distinguish
type PoolKey = tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None, uuid.UUID | None]
type Piece = tuple[Decimal, Decimal, datetime]  # quantity, value, age


def money(amount: Decimal) -> Decimal:
    value = amount.quantize(STEP, rounding=ROUND_HALF_UP)
    if abs(value) >= MONEY_LIMIT:
        message = "The value is out of range."
        raise ValidationFailed(
            message,
            message_bn="মূল্য সীমার বাইরে।",
            details=[{"field": "unit_cost", "code": "out_of_range", "message": message}],
        )
    return value


def _share(value: Decimal, part: Decimal, whole: Decimal) -> Decimal:
    return value if part >= whole else money(value * part / whole)


def _pool_order(key: PoolKey) -> tuple[tuple[bool, str], ...]:
    return tuple((part is not None, str(part or "")) for part in key)


@dataclass
class _Pool:
    row: ItemValuation
    layers: list[CostLayer] | None = None  # FIFO only, loaded when first needed


class Valuation:
    """The pools one posting touches. `lock()` first, then value the lines in order, then `save()`."""

    def __init__(self, organization: Organization, method: str, actor: User | None, now: datetime) -> None:
        self.organization, self.method, self.actor, self.now = organization, method, actor, now
        self.fifo = method == ValuationMethod.FIFO
        self.per_warehouse = settings_selectors.get(SCOPE_SETTING, org=organization) == "WAREHOUSE"
        self.pools: dict[PoolKey, _Pool] = {}
        self.new_layers: list[CostLayer] = []
        self.changed_layers: dict[uuid.UUID, CostLayer] = {}
        self.consumed: list[tuple[CostLayer, Decimal, Decimal]] = []

    def key(
        self, item_id: uuid.UUID, warehouse_id: uuid.UUID, lot_id: uuid.UUID | None, unit_id: uuid.UUID | None
    ) -> PoolKey:
        specific = self.method == ValuationMethod.SPECIFIC
        return (
            item_id,
            warehouse_id if self.per_warehouse else None,
            lot_id if specific else None,
            unit_id if specific else None,
        )

    # ------------------------------------------------------------ locks
    def lock(self, keys: Iterable[PoolKey]) -> None:
        """Create the missing pools, then lock every pool of the posting in one fixed order. Taken after the balance
        rows, by every posting, so the two sets of locks cannot wait for each other."""
        ordered = sorted(set(keys), key=_pool_order)
        ItemValuation.objects.bulk_create(
            [
                ItemValuation(
                    organization=self.organization, item_id=item, warehouse_id=warehouse, lot_id=lot, unit_id=unit,
                    method=self.method, created_by=self.actor, updated_by=self.actor,
                )
                for item, warehouse, lot, unit in ordered
            ],
            ignore_conflicts=True,
        )  # fmt: skip
        for item, warehouse, lot, unit in ordered:
            place = Q(warehouse__isnull=True) if warehouse is None else Q(warehouse_id=warehouse)
            row = ItemValuation.objects.select_for_update().get(
                place, organization=self.organization, item_id=item, lot_id=lot, unit_id=unit
            )
            self.pools[(item, warehouse, lot, unit)] = _Pool(row)

    def row(self, key: PoolKey) -> ItemValuation:
        return self.pools[key].row

    def _layers(self, pool: _Pool) -> list[CostLayer]:
        if pool.layers is None:
            pool.layers = list(
                CostLayer.objects.select_for_update()
                .filter(organization=self.organization, valuation=pool.row, remaining_qty__gt=0)
                .order_by("received_at", "id")
            )
        return pool.layers

    # ------------------------------------------------------------ the three things that can happen to a pool
    def _cost_of(self, pool: _Pool, qty: Decimal, *, consume: bool) -> tuple[Decimal, list[Piece]]:
        """What `qty` leaving the pool is worth, as pieces with their age. `consume` takes it off the FIFO layers."""
        row = pool.row
        if not self.fifo:
            value = _share(row.value, qty, row.qty) if row.qty > 0 else ZERO
            return value, [(qty, value, self.now)]
        left, pieces = qty, []
        for layer in self._layers(pool):
            if left <= 0:
                break
            if layer.remaining_qty <= 0:
                continue
            taken = min(left, layer.remaining_qty)
            value = _share(layer.remaining_value, taken, layer.remaining_qty)
            pieces.append((taken, value, layer.received_at))
            left -= taken
            if consume:
                layer.remaining_qty -= taken
                layer.remaining_value -= value
                self.consumed.append((layer, taken, value))
                self._touch(layer)
        if left > 0:  # beyond what is held: negative stock, worth nothing
            pieces.append((left, ZERO, self.now))
        return sum((value for _, value, _ in pieces), ZERO), pieces

    def _touch(self, layer: CostLayer) -> None:
        if not layer._state.adding:
            self.changed_layers[layer.pk] = layer

    def _take(self, pool: _Pool, qty: Decimal) -> tuple[Decimal, list[Piece]]:
        value, pieces = self._cost_of(pool, qty, consume=True)
        self._move(pool.row, -qty, -value)
        return value, pieces

    def _put(self, pool: _Pool, pieces: list[Piece]) -> Decimal:
        """Add the pieces; the units that only cover a deficit carry no value."""
        deficit = max(-pool.row.qty, ZERO)
        total, accepted = ZERO, ZERO
        for qty, value, age in pieces:
            total += qty
            covered = min(deficit, qty)
            deficit -= covered
            if covered == qty:
                continue
            if covered:
                value = _share(value, qty - covered, qty)
            accepted += value
            if self.fifo:
                layer = CostLayer(
                    organization=self.organization, valuation=pool.row, received_at=age, qty=qty - covered,
                    value=value, remaining_qty=qty - covered, remaining_value=value, created_by=self.actor,
                    updated_by=self.actor,
                )  # fmt: skip
                self._layers(pool).append(layer)
                self._layers(pool).sort(key=lambda x: x.received_at)
                self.new_layers.append(layer)
        self._move(pool.row, total, accepted)
        return accepted

    def _move(self, row: ItemValuation, qty: Decimal, value: Decimal) -> None:
        row.qty += qty
        row.value = money(row.value + value)
        if row.qty > 0:
            row.avg_cost = money(row.value / row.qty)

    # ------------------------------------------------------------ one line
    def line(
        self, item: Item, qty: Decimal, cost: Decimal | None, source: PoolKey | None, target: PoolKey | None
    ) -> tuple[Decimal, Decimal]:
        """Value one line: (what leaves the source balance, what arrives at the target balance), both positive.
        `cost` is the value of the whole incoming line, None for "at the current cost"."""
        if source is not None and target is not None:
            if source == target:
                value, _ = self._cost_of(self.pools[source], qty, consume=False)
                return value, value
            value, pieces = self._take(self.pools[source], qty)
            return value, self._put(self.pools[target], pieces)
        if source is not None:
            return self._take(self.pools[source], qty)[0], ZERO
        assert target is not None  # a line has at least one side
        pool = self.pools[target]
        if cost is None:  # the pool's last average; a first receipt without a price takes the item's standard cost
            unit = pool.row.avg_cost
            if unit is None:
                unit = item.standard_cost or ZERO
            cost = money(qty * unit)
        return ZERO, self._put(pool, [(qty, cost, self.now)])

    # ------------------------------------------------------------ reversal
    def reverse(self, original: InventoryTransaction, movements: list[InventoryMovement]) -> list[Decimal]:
        """The value of each reversing movement, in the order of `movements` (the originals). It is the exact negation,
        except where average costing cannot give it back (the pool would go below zero, or hold value and no stock):
        then the pool is emptied of value and one movement carries the difference. FIFO restores the very layers, and
        refuses (422 `cost_layer_consumed`) when stock of a layer this transaction made has already left."""
        values = [-m.value_delta for m in movements]
        by_pool: dict[PoolKey, list[int]] = {}
        keys = {row.pk: (row.item_id, row.warehouse_id, row.lot_id, row.unit_id) for row in self._rows_of(movements)}
        for index, movement in enumerate(movements):
            if movement.valuation_id is not None:
                by_pool.setdefault(keys[movement.valuation_id], []).append(index)
        self.lock(by_pool)

        for key, indexes in by_pool.items():
            pool = self.pools[key]
            qty = pool.row.qty - sum((movements[i].qty_delta for i in indexes), ZERO)
            exact = sum((values[i] for i in indexes), ZERO)
            if self.fifo:
                value = self._restore_layers(original, pool, qty)
            else:
                value = pool.row.value + exact
                if qty <= 0 or value < 0:
                    value = ZERO
            difference = value - pool.row.value - exact
            if difference:
                values[indexes[0]] += difference
            self._move(pool.row, qty - pool.row.qty, value - pool.row.value)
        return values

    def _rows_of(self, movements: list[InventoryMovement]) -> list[ItemValuation]:
        ids = {m.valuation_id for m in movements if m.valuation_id is not None}
        return list(ItemValuation.objects.filter(organization=self.organization, pk__in=ids))

    def _restore_layers(self, original: InventoryTransaction, pool: _Pool, qty: Decimal) -> Decimal:
        """Undo what `original` did to the pool's layers; returns the value the layers then hold."""
        made = list(
            CostLayer.objects.select_for_update().filter(
                organization=self.organization, valuation=pool.row, source_txn=original
            )
        )
        used_by_original = list(
            CostLayerConsumption.objects.filter(organization=self.organization, txn=original, layer__valuation=pool.row)
            .select_related("layer")
            .order_by("layer__received_at", "layer_id")
        )
        own: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)  # what the transaction itself took from its layers
        for used in used_by_original:
            own[used.layer_id] += used.qty
        if any(layer.remaining_qty + own[layer.pk] != layer.qty for layer in made):
            message = "Stock received by this transaction has already been used. Reverse that first."
            raise UnprocessableError(
                message,
                message_bn="এই লেনদেনে আসা মজুত ইতিমধ্যে ব্যবহৃত হয়েছে। আগে সেটি রিভার্স করুন।",
                code="cost_layer_consumed",
                details=[{"field": "lines", "code": "cost_layer_consumed", "message": message}],
            )
        gone = {layer.pk for layer in made}
        for layer in made:
            layer.remaining_qty, layer.remaining_value = ZERO, ZERO
            self._touch(layer)
        held = {x.pk: x for x in self._layers(pool) if x.pk not in gone}
        room = max(qty, ZERO) - sum((x.remaining_qty for x in held.values()), ZERO)
        for used in used_by_original:
            if used.layer_id in gone:
                continue
            if room <= 0:  # the rest only covers a deficit made since: it stays worth nothing
                break
            layer = held.get(used.layer_id) or self.changed_layers.get(used.layer_id) or used.layer
            back = min(used.qty, room)
            layer.remaining_qty += back
            layer.remaining_value += _share(used.value, back, used.qty)
            held[layer.pk] = layer
            self._touch(layer)
            room -= back
        return sum((x.remaining_value for x in held.values()), ZERO)

    # ------------------------------------------------------------ writing
    def save(self, txn: InventoryTransaction) -> None:
        for layer in self.new_layers:
            layer.source_txn = txn
        CostLayer.objects.bulk_create(self.new_layers)
        for layer in self.changed_layers.values():
            CostLayer.objects.filter(pk=layer.pk).update(
                remaining_qty=layer.remaining_qty,
                remaining_value=layer.remaining_value,
                updated_at=self.now,
                updated_by=self.actor,
            )
        # A layer made and used up by this same posting is saved by now, so its use can be recorded.
        CostLayerConsumption.objects.bulk_create(
            [
                CostLayerConsumption(organization=self.organization, txn=txn, layer=layer, qty=qty, value=value)
                for layer, qty, value in self.consumed
            ]
        )
        for pool in self.pools.values():
            row = pool.row
            ItemValuation.objects.filter(pk=row.pk).update(
                qty=row.qty,
                value=row.value,
                avg_cost=row.avg_cost,
                version=F("version") + 1,
                updated_at=self.now,
                updated_by=self.actor,
            )
