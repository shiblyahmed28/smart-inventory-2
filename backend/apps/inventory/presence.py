"""The inventory app's answer to "does this warehouse or location still hold stock?" (`warehouses.stock_presence`)."""

from __future__ import annotations

import uuid

from django.db.models import Q

from .models import InventoryBalance, InventoryMovement

_NOT_EMPTY = ~Q(on_hand=0) | Q(reserved__gt=0)


class DatabaseStockPresence:
    def warehouse_holds_stock(self, organization_id: uuid.UUID, warehouse_id: uuid.UUID) -> bool:
        return InventoryBalance.objects.filter(
            _NOT_EMPTY, organization_id=organization_id, warehouse_id=warehouse_id
        ).exists()

    def location_holds_stock(self, organization_id: uuid.UUID, location_id: uuid.UUID) -> bool:
        return InventoryBalance.objects.filter(
            _NOT_EMPTY, organization_id=organization_id, location_id=location_id
        ).exists()


def has_postings(organization_id: uuid.UUID) -> bool:
    return InventoryMovement.objects.filter(organization_id=organization_id).exists()
