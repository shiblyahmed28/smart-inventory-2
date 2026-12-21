"""Three months of demonstration history for SPECTRUM-DEMO (8.7, D-079): opening stock, then on every working day
receipts and issues, with returns, adjustments and transfers, ending on the quantities the demo story needs
(docs/REQUIREMENTS.md §2). Everything goes through the same document and posting services as the screens
(invariant 7); only the clock is set back. The random numbers have a fixed seed, so every run tells the same story."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.utils import timezone

from apps.masterdata import selectors as masterdata
from apps.masterdata.models import Item, Tracking
from apps.warehouses import selectors as warehouses
from core.accounts import selectors as accounts
from core.common.seeding import SeedResult, as_of
from core.organizations.models import Organization

from . import selectors
from .models import TransactionType
from .services import transfers
from .services.documents import adjustment, returns, stock_in, stock_out
from .services.documents.drafts import DocumentLine
from .services.posting import PostingLine, PostingRequest, post_transaction

DAYS = 92
# who keeps each warehouse, and how many items it opens with
KEEPERS = {"WH-A": ("abul", 240), "WH-B": ("hossain", 130), "WH-C": ("nazrul", 60)}
# the story's two items, their quantity at the end in WH-A, WH-B and WH-C; history leaves them alone
PEN, PAPER = "Ball Pen Blue", "A4 Paper 70 gsm"
FIXED = {PEN: (100, 200, 40), PAPER: (500, 20, 30)}


@dataclass
class _Warehouse:
    code: str
    pk: Any
    keeper: Any
    places: list[Any]
    items: list[Item]
    stock: dict[tuple[Any, Any], Decimal] = field(default_factory=dict)  # (item, location) -> quantity


def _key(*parts: object) -> str:
    return "seed-story-" + "-".join(str(p) for p in parts)


class _Story:
    def __init__(self, organization: Organization) -> None:
        self.organization = organization
        self.random = random.Random(87)  # noqa: S311  (the same story every time)
        self.users = {u.username: u for u in accounts.users_of(organization)}
        self.statuses = {x.code: x for x in selectors.statuses(organization)}
        self.suppliers = list(masterdata.suppliers(organization).filter(is_active=True).order_by("code")[:10])
        self.receivers = list(masterdata.parties(organization).filter(is_active=True).order_by("name_en")[:20])
        self.posted = 0
        self.lot_no = 0

    def _qty(self, low: int, high: int) -> Decimal:
        return Decimal(self.random.randint(low, high))

    def _cost(self, item: Item) -> Decimal:
        return item.standard_cost if item.standard_cost is not None else Decimal(100)

    def warehouse(self, code: str, keeper: str, items: list[Item]) -> _Warehouse:
        warehouse = warehouses.warehouses(self.organization).get(code=code)
        places = list(
            warehouses.locations(self.organization)
            .filter(warehouse=warehouse, is_receivable=True, is_pickable=True, system_type="")
            .exclude(children__isnull=False)
            .order_by("full_code")
        )
        return _Warehouse(code, warehouse.pk, self.users[keeper], places, items)

    def opening(self, at: _Warehouse) -> None:
        lines = []
        for number, item in enumerate(at.items):
            place = at.places[number % len(at.places)]
            qty = self._qty(20, 400)
            at.stock[(item.pk, place.pk)] = qty
            lines.append(self._opening_line(item, place.pk, qty))
        fixed = list(masterdata.items(self.organization).filter(name_en__in=FIXED).order_by("name_en"))
        position = list(KEEPERS).index(at.code)
        for number, item in enumerate(fixed):
            lines.append(self._opening_line(item, at.places[number].pk, Decimal(FIXED[item.name_en][position])))
        request = PostingRequest(
            self.organization, TransactionType.OPENING, at.pk, tuple(lines), remarks="Demo opening stock"
        )
        post_transaction(request, at.keeper, _key("opening", at.code))
        self.posted += 1

    def _opening_line(self, item: Item, location_id: Any, qty: Decimal) -> PostingLine:
        return PostingLine(
            item_id=item.pk,
            qty=qty,
            uom_id=item.base_uom_id,
            to_location_id=location_id,
            to_status_id=self.statuses["AVAILABLE"].pk,
            unit_cost=self._cost(item),
        )

    def _document(
        self, kind: Any, at: _Warehouse, header: dict[str, Any], lines: Sequence[DocumentLine], actor: Any = None
    ) -> None:
        document = kind.create(actor or at.keeper, self.organization, at.pk, header, list(lines))
        poster = self.users["orgadmin"] if kind is adjustment else at.keeper  # an adjustment needs a second person
        document.refresh_from_db(fields=["version"])
        kind.post(poster, self.organization, document.pk, document.etag, _key(document.pk.hex))
        self.posted += 1

    def receive(self, at: _Warehouse) -> None:
        lines = []
        for item in self.random.sample(at.items, self.random.randint(3, 6)):
            place = self.random.choice(at.places)
            qty = self._qty(10, 120)
            at.stock[(item.pk, place.pk)] = at.stock.get((item.pk, place.pk), Decimal(0)) + qty
            lines.append(DocumentLine(item_id=item.pk, qty=qty, location_id=place.pk, unit_cost=self._cost(item)))
        supplier = self.random.choice(self.suppliers)
        self._document(stock_in, at, {"supplier_id": supplier.pk, "reference_no": f"CH-{self.posted:04d}"}, lines)

    def issue(self, at: _Warehouse) -> None:
        held = sorted((k for k, v in at.stock.items() if v >= 2), key=str)
        lines = []
        for key in self.random.sample(held, self.random.randint(1, 4)):
            qty = self._qty(1, max(1, int(at.stock[key] // 4)))
            at.stock[key] -= qty
            lines.append(DocumentLine(item_id=key[0], qty=qty, location_id=key[1]))
        receiver = self.random.choice(self.receivers)
        self._document(stock_out, at, {"counterparty_id": receiver.pk, "purpose": "Office use"}, lines)

    def give_back(self, at: _Warehouse) -> None:
        item_id, place = self.random.choice(sorted(at.stock, key=str))
        receiver = self.random.choice(self.receivers)
        line = DocumentLine(item_id=item_id, qty=self._qty(1, 3), location_id=place)
        self._document(returns, at, {"counterparty_id": receiver.pk, "remarks": "Unused, returned"}, [line])

    def correct(self, at: _Warehouse) -> None:
        item_id, place = self.random.choice(sorted((k for k, v in at.stock.items() if v >= 3), key=str))
        qty = self._qty(1, 3)
        at.stock[(item_id, place)] -= qty
        line = DocumentLine(item_id=item_id, qty=qty, location_id=place, direction="OUT")
        header = {"reason_code": "COUNT_CORRECTION", "remarks": "Shelf count"}
        self._document(adjustment, at, header, [line], actor=self.users["nazrul"])

    def transfer(self, source: _Warehouse, destination: _Warehouse, short: bool) -> None:
        keys = sorted((k for k, v in source.stock.items() if v >= 20), key=str)
        lines = []
        for key in self.random.sample(keys, 2):
            qty = self._qty(5, 15)
            source.stock[key] -= qty
            lines.append(transfers.TransferLine(item_id=key[0], qty=qty, from_location_id=key[1]))
        organization = self.organization
        made = transfers.create(source.keeper, organization, source.pk, destination.pk, {}, lines)
        transfers.dispatch(source.keeper, organization, made.pk, _key("dispatch", made.number))
        sent = list(made.lines.order_by("line_no"))
        parts = [
            transfers.Part(x.pk, x.base_qty - (1 if short and n == 0 else 0), destination.places[n].pk)
            for n, x in enumerate(sent)
        ]
        transfers.receive(destination.keeper, organization, made.pk, parts, _key("receive", made.number))
        if short:
            transfers.resolve_discrepancy(
                self.users["orgadmin"], organization, made.pk, transfers.WRITE_OFF, [],
                _key("lost", made.number), reason_code="THEFT", remarks="Lost on the road",
            )  # fmt: skip
        for part, line in zip(parts, lines, strict=True):
            key = (line.item_id, part.location_id)
            destination.stock[key] = destination.stock.get(key, Decimal(0)) + Decimal(str(part.qty))
        self.posted += 1

    def run_low(self, at: _Warehouse) -> None:
        """One item with a reorder point ends below it, so the low-stock alert has something to say."""
        policies = warehouses.item_policies(self.organization).filter(warehouse_id=at.pk, reorder_point__gt=0)
        for policy in policies.order_by("item__code"):
            held = {k: v for k, v in at.stock.items() if k[0] == policy.item_id and v > 0}
            spare = sum(held.values(), Decimal(0)) - (policy.reorder_point or 0) // 2
            if spare <= 0:
                continue
            lines = []
            for key, qty in sorted(held.items(), key=str):
                taken = min(qty, spare)
                if taken > 0:
                    at.stock[key] -= taken
                    spare -= taken
                    lines.append(DocumentLine(item_id=key[0], qty=taken, location_id=key[1]))
            self._document(stock_out, at, {"counterparty_id": self.receivers[0].pk, "purpose": "Project"}, lines)
            return

    def expiring(self, at: _Warehouse, items: list[Item], today: datetime) -> None:
        """A few lots close to their expiry date, for the expiry report and the dashboard."""
        for item in items:
            self.lot_no += 1
            line = DocumentLine(
                item_id=item.pk,
                qty=self._qty(5, 30),
                lot_no=f"LOT-{self.lot_no:03d}",
                expiry_date=(today + timedelta(days=10 * self.lot_no)).date(),
                unit_cost=self._cost(item),
            )
            self._document(stock_in, at, {"supplier_id": self.suppliers[0].pk}, [line])

    def laptops(self, at: _Warehouse, item: Item, count: int) -> None:
        lines = [
            DocumentLine(item_id=item.pk, qty=Decimal(1), serial_no=f"SN-LT-{n:04d}", unit_cost=Decimal(65000))
            for n in range(1, count + 1)
        ]
        self._document(stock_in, at, {"supplier_id": self.suppliers[0].pk, "reference_no": "PO-LAPTOP"}, lines)


def already_told(organization: Organization) -> bool:
    return selectors.transactions(organization, None, {}).exists()


def tell(organization: Organization) -> SeedResult:
    story = _Story(organization)
    today = timezone.localtime(timezone.now()).replace(hour=10, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=DAYS)
    active = masterdata.items(organization).filter(is_active=True).exclude(name_en__in=FIXED).order_by("code")
    # every third item stays without stock, for the opening-stock import and the mass stock in of the demo
    bulk = [x for n, x in enumerate(active.filter(tracking_mode=Tracking.BULK)) if n % 3]
    lots = list(active.filter(tracking_mode=Tracking.LOT)[:4])
    laptop = active.filter(tracking_mode=Tracking.SERIALIZED, name_en__startswith="Laptop").first()

    places = {}
    offset = 0
    for code, (keeper, count) in KEEPERS.items():
        share = bulk[offset : offset + count]
        places[code] = story.warehouse(code, keeper, share if len(share) >= 10 else bulk[:count])  # a small catalogue
        offset += count // 2  # the warehouses share part of the range, so combined reports have something to add up
    a, b = places["WH-A"], places["WH-B"]

    with as_of(start):
        for at in places.values():
            story.opening(at)
        if laptop is not None:
            story.laptops(a, laptop, 8)
    worked = 0  # by working days: a calendar step would land on the same weekday, a day off perhaps
    for day in range(1, DAYS):
        moment = datetime.combine((start + timedelta(days=day)).date(), time(10), tzinfo=start.tzinfo)
        if moment.weekday() in (4, 5):  # Friday and Saturday
            continue
        worked += 1
        for number in range(story.random.randint(4, 7)):
            at = a if number % 2 == 0 else story.random.choice(list(places.values()))
            with as_of(moment + timedelta(minutes=45 * number)):
                (story.receive if number < 2 else story.issue)(at)
        with as_of(moment + timedelta(hours=6)):
            if worked % 5 == 1:
                story.transfer(a, b, short=worked % 20 == 1)
            elif worked % 5 == 3:
                story.give_back(story.random.choice(list(places.values())))
            elif worked % 10 == 5:
                story.correct(story.random.choice([a, places["WH-C"]]))
    with as_of(today - timedelta(days=2)):
        story.expiring(a, lots, today)
        story.run_low(a)
    return SeedResult(created=story.posted)
