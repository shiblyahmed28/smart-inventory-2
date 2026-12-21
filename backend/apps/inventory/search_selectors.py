"""The stock side of the header search (8.6): units, lots, documents and transfers in the warehouses given."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import datetime

from django.db.models import Exists, OuterRef, Q

from core.organizations.models import Organization

from . import selectors
from .models import DocumentKind, InventoryBalance, InventoryMovement, InventoryUnit

# the address of the screen of each kind of document
DOCUMENT_PATHS = {
    DocumentKind.STOCK_IN: "stock-in",
    DocumentKind.STOCK_OUT: "stock-out",
    DocumentKind.RETURN: "returns",
    DocumentKind.ADJUSTMENT: "adjustments",
    DocumentKind.STATUS_CHANGE: "status-changes",
    DocumentKind.POOL_MOVE: "pool-moves",
}


def units(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], term: str, limit: int
) -> list[InventoryUnit]:
    """By OID or serial number, among the units that are in these warehouses now."""
    rows = selectors.units(organization).filter(current_warehouse_id__in=warehouse_ids)
    return list(rows.filter(Q(oid__icontains=term) | Q(serial_no__icontains=term))[:limit])


def lots(organization: Organization, warehouse_ids: Collection[uuid.UUID], term: str, limit: int) -> list:
    """By lot number, among the lots these warehouses hold or have held."""
    held = InventoryBalance.objects.filter(lot_id=OuterRef("pk"), warehouse_id__in=warehouse_ids)
    moved = InventoryMovement.objects.filter(lot_id=OuterRef("pk"), warehouse_id__in=warehouse_ids)
    rows = selectors.lots(organization).filter(lot_no__icontains=term)
    return list(rows.filter(Exists(held) | Exists(moved))[:limit])


def documents(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], term: str, limit: int
) -> list[tuple[str, str, str]]:
    """(number, path in the web app, warehouse code) of transactions and transfers whose number holds `term`, newest
    first."""
    found: list[tuple[datetime, str, str, str]] = []
    transfers = selectors.transfers(organization, warehouse_ids, {}).filter(number__icontains=term)
    for transfer in transfers.order_by("-created_at", "-id")[:limit]:
        place = transfer.source_warehouse.code
        found.append((transfer.created_at, transfer.number, f"/transfers/{transfer.pk}", place))
    transactions = (
        selectors.transactions(organization, warehouse_ids, {})
        .filter(number__icontains=term)
        .prefetch_related("document")
        .order_by("-posted_at", "-id")
    )
    for txn in transactions[:limit]:
        document = getattr(txn, "document", None)
        path = (
            f"/{DOCUMENT_PATHS[DocumentKind(document.kind)]}/{document.pk}"
            if document is not None
            else f"/stock/transactions/{txn.pk}"
        )
        found.append((txn.posted_at or txn.created_at, txn.number, path, txn.warehouse.code))
    found.sort(key=lambda x: x[0], reverse=True)
    return [(number, path, place) for _, number, path, place in found[:limit]]
