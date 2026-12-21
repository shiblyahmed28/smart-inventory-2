"""The warehouse directory the authorization engine uses (`core.rbac.directory`)."""

from __future__ import annotations

import uuid
from collections.abc import Collection

from .models import Warehouse


class DatabaseWarehouseDirectory:
    def in_units(self, organization_id: uuid.UUID, unit_ids: Collection[uuid.UUID]) -> frozenset[uuid.UUID]:
        if not unit_ids:
            return frozenset()
        return frozenset(
            Warehouse.objects.filter(organization_id=organization_id, org_unit_id__in=unit_ids).values_list(
                "id", flat=True
            )
        )

    def codes_of(self, organization_id: uuid.UUID, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not ids:
            return {}
        rows = Warehouse.objects.filter(organization_id=organization_id, pk__in=ids).values_list("id", "code")
        return dict(rows)

    def ids_of(self, organization_id: uuid.UUID, codes: Collection[str]) -> dict[str, uuid.UUID]:
        if not codes:
            return {}
        rows = Warehouse.objects.filter(organization_id=organization_id, code__in=codes).values_list("code", "id")
        return dict(rows)
