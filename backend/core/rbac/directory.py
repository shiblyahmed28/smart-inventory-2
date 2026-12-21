"""How the authorization engine learns about warehouses without importing the warehouses app (`core` never imports
`apps`, import-linter). The warehouses app registers an implementation at startup (`WarehousesConfig.ready`); until one
is registered no warehouse exists. The engine uses it to turn an organization unit into the warehouses under it (so a
warehouse added to the unit later is in reach at once), and to validate and label the warehouse lists of roles and
assignments."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Protocol


class WarehouseDirectory(Protocol):
    def in_units(self, organization_id: uuid.UUID, unit_ids: Collection[uuid.UUID]) -> frozenset[uuid.UUID]:
        """Ids of the organization's warehouses (any status) whose organization unit is one of `unit_ids`."""

    def codes_of(self, organization_id: uuid.UUID, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
        """code by id for those of `ids` that are warehouses of the organization (others are left out)."""

    def ids_of(self, organization_id: uuid.UUID, codes: Collection[str]) -> dict[str, uuid.UUID]:
        """id by code for those of `codes` that are warehouses of the organization."""


class _NoWarehouses:
    def in_units(self, organization_id: uuid.UUID, unit_ids: Collection[uuid.UUID]) -> frozenset[uuid.UUID]:
        return frozenset()

    def codes_of(self, organization_id: uuid.UUID, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
        return {}

    def ids_of(self, organization_id: uuid.UUID, codes: Collection[str]) -> dict[str, uuid.UUID]:
        return {}


_directory: WarehouseDirectory = _NoWarehouses()


def register_warehouse_directory(directory: WarehouseDirectory) -> None:
    global _directory
    _directory = directory


def warehouses() -> WarehouseDirectory:
    return _directory
