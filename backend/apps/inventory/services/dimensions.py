"""Which pool and grade a line outside the posting service means (CR-101): drafts, reservations and transfers store
them. The posting service has its own batch version, under its locks."""

from __future__ import annotations

import uuid
from collections.abc import Collection

from core.common.exceptions import NotFoundError
from core.organizations.models import Organization

from ..models import InventoryBalance, StockGrade, StockPool
from .defaults import default_dimension_ids


class Resolver:
    """Fills what a line leaves out: what the unit it names is held in, else the organization's default. A pool or
    grade of another organization is 404."""

    def __init__(self, organization: Organization, unit_ids: Collection[uuid.UUID | None] = ()) -> None:
        self.default = default_dimension_ids(organization)
        self.pools = set(StockPool.objects.for_org(organization).values_list("pk", flat=True))
        self.grades = set(StockGrade.objects.for_org(organization).values_list("pk", flat=True))
        self.held = {
            row.unit_id: (row.pool_id, row.grade_id)
            for row in InventoryBalance.objects.for_org(organization).filter(
                unit_id__in={x for x in unit_ids if x}, on_hand__gt=0
            )
        }

    def __call__(
        self, pool_id: uuid.UUID | None, grade_id: uuid.UUID | None, unit_id: uuid.UUID | None = None
    ) -> tuple[uuid.UUID, uuid.UUID]:
        held = self.held.get(unit_id, self.default) if unit_id else self.default
        pool_id, grade_id = pool_id or held[0], grade_id or held[1]
        if pool_id not in self.pools or grade_id not in self.grades:
            raise NotFoundError()
        return pool_id, grade_id
