"""Does a warehouse or a location still hold stock? The warehouses app has to ask before it lets one be deactivated,
but the balances belong to the inventory app, which depends on this one. So the inventory app registers an answer at
startup (`InventoryConfig.ready`), the same way the authorization engine learns about warehouses
(`core.rbac.directory`). Until one is registered nothing holds stock."""

from __future__ import annotations

import uuid
from typing import Protocol


class StockPresence(Protocol):
    def warehouse_holds_stock(self, organization_id: uuid.UUID, warehouse_id: uuid.UUID) -> bool:
        """True if any balance of the warehouse is not zero (negative counts), or has something reserved."""

    def location_holds_stock(self, organization_id: uuid.UUID, location_id: uuid.UUID) -> bool:
        """Same, for one location (not its sub-locations: an active sub-location already blocks deactivation)."""


class _NoStock:
    def warehouse_holds_stock(self, organization_id: uuid.UUID, warehouse_id: uuid.UUID) -> bool:
        return False

    def location_holds_stock(self, organization_id: uuid.UUID, location_id: uuid.UUID) -> bool:
        return False


_presence: StockPresence = _NoStock()


def register_stock_presence(presence: StockPresence) -> None:
    global _presence
    _presence = presence


def presence() -> StockPresence:
    return _presence
