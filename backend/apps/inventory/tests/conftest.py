"""Fixtures for the ledger tests. A DRAFT is built by hand (the database guards it); anything posted goes through
the posting service."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from apps.inventory.models import (
    InventoryTransaction,
    TransactionLine,
)
from apps.inventory.services import defaults, posting
from apps.warehouses import services as wh


@pytest.fixture
def actor(two_orgs):
    return two_orgs.a.user


@pytest.fixture
def org(two_orgs):
    return two_orgs.a.organization


@pytest.fixture
def statuses(org):
    defaults.ensure_defaults(org)
    from apps.inventory import selectors

    return {s.code: s for s in selectors.statuses(org)}


@pytest.fixture
def dims(org):
    """The default pool and grade, as the columns of a row built by hand."""
    pool, grade = defaults.default_dimension_ids(org)
    return {"pool_id": pool, "grade_id": grade}


@pytest.fixture
def make_warehouse(actor, org):
    def build(code: str = "WH-A"):
        return wh.create_warehouse(actor, org, {"code": code, "name_en": f"Store {code}"})

    return build


@pytest.fixture
def warehouse(make_warehouse):
    return make_warehouse()


@pytest.fixture
def location(actor, warehouse):
    return wh.create_location(actor, warehouse, {"code": "Z1"})


@pytest.fixture
def uom(actor, org):
    from apps.masterdata import services as md

    return md.create_uom(actor, org, {"code": "EACH", "name_en": "Each", "uom_class": "COUNT"})


@pytest.fixture
def item(actor, org, uom):
    from apps.masterdata import services as md

    kind = md.create_item_type(actor, org, {"code": "CONSUMABLE", "name_en": "Consumable", "default_uom": uom.pk})
    category = md.create_category(actor, org, {"code": "CAT", "name_en": "Category", "sku_prefix": "TST"})
    return md.create_item(actor, org, {"name_en": "Paper", "category": category.pk, "item_type": kind.pk})


@pytest.fixture
def make_draft(org, warehouse, location, item, uom, statuses, dims):
    """A DRAFT receipt of 5 pieces at 10.00 each."""

    def build(number: str = "RCV-2026-000001", **extra) -> InventoryTransaction:
        txn = InventoryTransaction.objects.create(
            organization=org, number=number, txn_type=extra.pop("txn_type", "RECEIPT"), warehouse=warehouse, **extra
        )
        TransactionLine.objects.create(
            organization=org,
            txn=txn,
            line_no=1,
            item=item,
            to_location=location,
            to_status=statuses["AVAILABLE"],
            qty=Decimal("5"),
            uom=uom,
            base_qty=Decimal("5"),
            unit_cost=Decimal("10"),
            **dims,
        )
        return txn

    return build


@pytest.fixture
def post(actor, org):
    """Post the draft built above through the posting service, the only path that writes the ledger. The service makes
    its own document, so the draft is dropped."""

    def run(txn: InventoryTransaction) -> InventoryTransaction:
        line = txn.lines.get()
        request = posting.PostingRequest(
            organization=org,
            txn_type=txn.txn_type,
            warehouse_id=txn.warehouse_id,
            lines=(
                posting.PostingLine(
                    item_id=line.item_id,
                    qty=line.qty,
                    uom_id=line.uom_id,
                    to_location_id=line.to_location_id,
                    to_status_id=line.to_status_id,
                    unit_cost=line.unit_cost,
                ),
            ),
        )
        txn.lines.all().delete()
        txn.delete()
        return posting.post_transaction(request, actor, str(uuid.uuid4())).transaction

    return run


@pytest.fixture
def posted(make_draft, post):
    return post(make_draft())
