"""One organization with a warehouse, two places, items and the statuses: what the posting tests post into. Stock is
only ever made by calling the posting service (invariant 7)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from apps.inventory import selectors
from apps.inventory.models import InventoryBalance, InventoryMovement, InventoryTransaction, TransactionLine
from apps.inventory.services import defaults, units
from apps.inventory.services.posting import PostingLine, PostingRequest, PostingResult, post_transaction
from apps.masterdata import services as md
from apps.warehouses import services as wh
from core.organizations import services as organizations
from core.settings_registry import services as settings_services


@dataclass
class World:
    actor: Any
    org: Any
    warehouse: Any
    a: Any
    b: Any
    each: Any
    box: Any
    item: Any
    other: Any
    kind: Any
    category: Any
    statuses: dict[str, Any]
    receiver: Any

    def new_item(self, name: str = "Thing", **extra: Any) -> Any:
        return md.create_item(
            self.actor, self.org, {"name_en": name, "category": self.category.pk, "item_type": self.kind.pk, **extra}
        )

    def lot(self, item: Any, lot_no: str) -> uuid.UUID:
        return units.create_lot(self.actor, self.org, {"item": item.pk, "lot_no": lot_no}).pk

    def line(
        self, qty: Any = 5, *, item: Any = None, source: Any = None, target: Any = None, from_status: str = "AVAILABLE",
        to_status: str = "AVAILABLE", uom: Any = None, **extra: Any,
    ) -> PostingLine:  # fmt: skip
        return PostingLine(
            item_id=(item or self.item).pk,
            qty=Decimal(qty),
            uom_id=(uom or self.each).pk,
            from_location_id=source.pk if source else None,
            to_location_id=target.pk if target else None,
            from_status_id=self.statuses[from_status].pk if source else None,
            to_status_id=self.statuses[to_status].pk if target else None,
            **extra,
        )

    def request(self, txn_type: str, *lines: PostingLine, **extra: Any) -> PostingRequest:
        if txn_type == "ISSUE":
            extra.setdefault("counterparty_id", self.receiver.pk)
        extra.setdefault("warehouse_id", self.warehouse.pk)
        return PostingRequest(organization=self.org, txn_type=txn_type, lines=lines, **extra)

    def post(self, txn_type: str, *lines: PostingLine, key: str | None = None, **extra: Any) -> PostingResult:
        return post_transaction(self.request(txn_type, *lines, **extra), self.actor, key or str(uuid.uuid4()))

    def receive(self, qty: Any = 5, *, item: Any = None, to: Any = None, **extra: Any) -> PostingResult:
        return self.post("RECEIPT", self.line(qty, item=item, target=to or self.a), **extra)

    def issue(self, qty: Any = 5, *, item: Any = None, frm: Any = None, **extra: Any) -> PostingResult:
        return self.post("ISSUE", self.line(qty, item=item, source=frm or self.a), **extra)

    def on_hand(self, location: Any = None, item: Any = None, status: str = "AVAILABLE") -> Decimal:
        row = InventoryBalance.objects.filter(
            organization=self.org, location=location or self.a, item=item or self.item, status=self.statuses[status]
        ).first()
        return row.on_hand if row else Decimal(0)

    def counts(self) -> tuple[int, int, int, int]:
        return tuple(  # type: ignore[return-value]
            model.objects.for_org(self.org).count()
            for model in (InventoryTransaction, TransactionLine, InventoryMovement, InventoryBalance)
        )

    def use(self, method: str, *, scope: str = "ORGANIZATION") -> None:
        """Choose the valuation method and average scope (before anything is posted)."""
        organizations.update_organization(self.actor, self.org, {"valuation_method": method})
        settings_services.set_value(self.actor, "valuation.average_scope", scope, organization=self.org)

    def allow_negative(self, value: bool = True) -> None:
        settings_services.set_value(
            self.actor, "inventory.allow_negative_stock", value, organization=self.org, warehouse_id=self.warehouse.pk
        )


def build_world(actor: Any, org: Any) -> World:
    defaults.ensure_defaults(org)
    each = md.create_uom(actor, org, {"code": "EACH", "name_en": "Each", "uom_class": "COUNT"})
    box = md.create_uom(actor, org, {"code": "BOX", "name_en": "Box", "uom_class": "COUNT"})
    md.create_conversion(actor, org, {"from_uom": box.pk, "to_uom": each.pk, "factor": "12"})
    kind = md.create_item_type(actor, org, {"code": "CONSUMABLE", "name_en": "Consumable", "default_uom": each.pk})
    category = md.create_category(actor, org, {"code": "CAT", "name_en": "Category", "sku_prefix": "TST"})
    item_data = {"category": category.pk, "item_type": kind.pk}
    item = md.create_item(actor, org, {"name_en": "Paper", **item_data})
    other = md.create_item(actor, org, {"name_en": "Pen", **item_data})
    warehouse = wh.create_warehouse(actor, org, {"code": "WH-A", "name_en": "Store"})
    a = wh.create_location(actor, warehouse, {"code": "A"})
    b = wh.create_location(actor, warehouse, {"code": "B"})
    return World(
        actor, org, warehouse, a, b, each, box, item, other, kind, category,
        {s.code: s for s in selectors.statuses(org)}, md.party_for(actor, organization=org, actor=actor),
    )  # fmt: skip
