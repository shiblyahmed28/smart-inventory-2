"""What a permission reaches: the whole organization, some organization units, or some warehouses. A scope given by an
organization unit also lists the warehouses under it (`warehouse_ids`), so warehouse-owned data is filtered by one
rule whichever way the scope was granted."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Scope:
    """`granted` False: the user does not hold the permission at all (403). Granted with an empty scope: allowed to
    use the permission but nothing is in reach yet (every object is a 404)."""

    granted: bool = False
    everything: bool = False
    org_unit_ids: frozenset[uuid.UUID] = field(default_factory=frozenset)
    warehouse_ids: frozenset[uuid.UUID] = field(default_factory=frozenset)  # listed ones plus those of the units

    def __bool__(self) -> bool:
        return self.granted

    def union(self, other: Scope) -> Scope:
        return Scope(
            granted=self.granted or other.granted,
            everything=self.everything or other.everything,
            org_unit_ids=self.org_unit_ids | other.org_unit_ids,
            warehouse_ids=self.warehouse_ids | other.warehouse_ids,
        )

    def contains(self, other: Scope) -> bool:
        """True when everything `other` reaches is also reached by `self` (the can't-grant test)."""
        if not self.granted:
            return False
        if self.everything:
            return True
        if other.everything:
            return False
        # An ORG_UNIT scope lists the warehouses under its units in `warehouse_ids`, so the comparison covers both.
        return other.org_unit_ids <= self.org_unit_ids and other.warehouse_ids <= self.warehouse_ids

    def includes_warehouse(self, warehouse_id: uuid.UUID | None) -> bool:
        return self.granted and (self.everything or (warehouse_id is not None and warehouse_id in self.warehouse_ids))

    def includes_unit(self, org_unit_id: uuid.UUID | None) -> bool:
        return self.granted and (self.everything or (org_unit_id is not None and org_unit_id in self.org_unit_ids))

    def to_dict(self) -> dict[str, Any]:
        return {
            "granted": self.granted,
            "everything": self.everything,
            "org_unit_ids": sorted(str(i) for i in self.org_unit_ids),
            "warehouse_ids": sorted(str(i) for i in self.warehouse_ids),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Scope:
        return cls(
            granted=bool(data["granted"]),
            everything=bool(data["everything"]),
            org_unit_ids=frozenset(uuid.UUID(i) for i in data["org_unit_ids"]),
            warehouse_ids=frozenset(uuid.UUID(i) for i in data["warehouse_ids"]),
        )


NO_ACCESS = Scope()
EVERYTHING = Scope(granted=True, everything=True)
