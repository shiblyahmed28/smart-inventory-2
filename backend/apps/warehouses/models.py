"""Warehouses, the location levels of an organization and the location tree (4.1).

A warehouse is a store, depot or site. Its places are one generic tree of `Location` rows (CONCEPT §16): the names of
the levels (Zone > Aisle > Rack > Shelf > Bin by default) live in `LocationLevel` and can be renamed or extended per
organization (or per warehouse), so another client can use Building > Floor > Room without a schema change.

`status` is the operational state; `is_active` is the soft-delete flag every master has. A database CHECK keeps them
equal (`is_active` is false exactly when the status is INACTIVE), so no row can say two different things.
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class WarehouseType(models.TextChoices):
    CENTRAL = "CENTRAL", "Central store"
    REGIONAL = "REGIONAL", "Regional store"
    DEPOT = "DEPOT", "Depot"
    WARD = "WARD", "Ward store"
    SITE = "SITE", "Site store"
    VIRTUAL_TRANSIT = "VIRTUAL_TRANSIT", "Virtual (in transit)"
    QUARANTINE = "QUARANTINE", "Quarantine"


class OperationalStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    INACTIVE = "INACTIVE", "Inactive"
    MAINTENANCE = "MAINTENANCE", "Under maintenance"
    BLOCKED = "BLOCKED", "Blocked"


class SystemLocation(models.TextChoices):
    """The four places every warehouse has from the day it is created. They cannot be moved or deactivated."""

    RECEIVING = "RECEIVING", "Receiving"
    DISPATCH = "DISPATCH", "Dispatch"
    IN_TRANSIT = "IN_TRANSIT", "In transit"
    QUARANTINE = "QUARANTINE", "Quarantine"


def _status_matches_active() -> Q:
    return Q(is_active=False, status=OperationalStatus.INACTIVE) | Q(is_active=True) & ~Q(
        status=OperationalStatus.INACTIVE
    )


class Warehouse(BaseModel, OrgOwnedModel, SoftDeleteModel):
    code = models.CharField(max_length=40)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    warehouse_type = models.CharField(max_length=20, choices=WarehouseType.choices, default=WarehouseType.CENTRAL)
    status = models.CharField(max_length=12, choices=OperationalStatus.choices, default=OperationalStatus.ACTIVE)
    # The unit a warehouse belongs to decides who reaches it through an ORG_UNIT scope (module doc rule 4).
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    address = models.TextField(blank=True, default="")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    # No allow-negative-stock column: the warehouse-level setting `inventory.allow_negative_stock` is the one source.

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_warehouse_code_per_org"),
            models.CheckConstraint(condition=_status_matches_active(), name="warehouse_active_matches_status"),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True) | Q(latitude__gte=-90, latitude__lte=90),
                name="warehouse_latitude_range",
            ),
            models.CheckConstraint(
                condition=Q(longitude__isnull=True) | Q(longitude__gte=-180, longitude__lte=180),
                name="warehouse_longitude_range",
            ),
        ]
        indexes = [models.Index(fields=["organization", "org_unit"], name="warehouse_org_unit_idx")]

    def __str__(self) -> str:
        return f"{self.code} {self.name_en}"


class LocationLevel(BaseModel, OrgOwnedModel):
    """The name of one depth of the location tree. A row with no warehouse is the organization's default set; a
    warehouse with its own rows uses those instead (all or nothing). Depth 1 is the top."""

    warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="levels")
    depth = models.PositiveSmallIntegerField()
    name_en = models.CharField(max_length=60)
    name_bn = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        ordering = ["depth"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "warehouse", "depth"], nulls_distinct=False, name="uniq_location_level_depth"
            ),
            models.CheckConstraint(condition=Q(depth__gte=1, depth__lte=10), name="location_level_depth_range"),
        ]

    def __str__(self) -> str:
        return f"{self.depth} {self.name_en}"


class Location(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """A node of a warehouse's location tree. `code` is the segment ("R2"); `full_code` is the path of segments
    ("A-03-R2-S4") and is what is printed, scanned and unique inside the warehouse. `path` is the ids of the ancestors
    and the node (`/a/b/c/`), so a subtree is one `startswith` query; the depth is the number of ids.

    Historical locations are never deleted (CONCEPT §17): they are deactivated (status INACTIVE)."""

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="locations")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    # "/<uuid>/…/": 1 + 37 characters a level, so 371 at the deepest allowed level (10); 400 leaves room.
    path = models.CharField(max_length=400, editable=False, default="")
    code = models.CharField(max_length=20)
    full_code = models.CharField(max_length=255)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(max_length=12, choices=OperationalStatus.choices, default=OperationalStatus.ACTIVE)
    system_type = models.CharField(max_length=12, choices=SystemLocation.choices, blank=True, default="")
    is_virtual = models.BooleanField(default=False)  # holds no physical stock place (in transit)
    # Hints for putaway and picking (FUTURE(12.1), FUTURE(11.1)); not posting rules: `can_post_to` ignores them.
    is_pickable = models.BooleanField(default=True)
    is_receivable = models.BooleanField(default=True)
    # Capacity: quantity in `capacity_uom`, weight in kilograms, volume in cubic metres. All optional.
    capacity_qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    capacity_uom = models.ForeignKey(
        "masterdata.UOM", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    capacity_weight = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    capacity_volume = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["warehouse__code", "full_code"]
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "full_code"], name="uniq_location_full_code_per_warehouse"),
            models.UniqueConstraint(
                fields=["warehouse", "system_type"],
                condition=~Q(system_type=""),
                name="uniq_system_location_per_warehouse",
            ),
            models.CheckConstraint(condition=_status_matches_active(), name="location_active_matches_status"),
            models.CheckConstraint(
                condition=(Q(capacity_qty__isnull=True) | Q(capacity_qty__gte=0))
                & (Q(capacity_weight__isnull=True) | Q(capacity_weight__gte=0))
                & (Q(capacity_volume__isnull=True) | Q(capacity_volume__gte=0)),
                name="location_capacity_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(capacity_qty__isnull=True) | Q(capacity_uom__isnull=False),
                name="location_capacity_qty_has_uom",
            ),
        ]
        # `path LIKE '/a/b/%'` (a subtree) can use a B-tree only with the pattern operator class.
        indexes = [
            models.Index(
                fields=["warehouse", "path"], opclasses=["", "varchar_pattern_ops"], name="location_warehouse_path_idx"
            )
        ]

    @property
    def depth(self) -> int:
        return self.path.count("/") - 1

    @property
    def is_system(self) -> bool:
        return bool(self.system_type)

    def __str__(self) -> str:
        return f"{self.full_code} {self.name_en}"


class AbcClass(models.TextChoices):
    A = "A", "A"
    B = "B", "B"
    C = "C", "C"


class ItemWarehousePolicy(BaseModel, OrgOwnedModel):
    """What one warehouse does with one item (4.2): whether it may hold it, the stock levels that raise a reorder
    alert, how long a refill takes, where it normally goes, and its ABC class. One row per (item, warehouse); a
    missing row means "no policy", not "not allowed" (`selectors.item_decision`). Quantities are in the item's base
    unit. Configuration, not history: a row is removed to go back to the default, and the audit entry keeps it.
    Reorder warnings (6.7) read `reorder_point` / `reorder_qty`; FUTURE(12.1): putaway reads `default_location`."""

    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="item_policies")
    is_allowed = models.BooleanField(default=True)
    min_qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    max_qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    reorder_point = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    reorder_qty = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(null=True, blank=True)
    default_location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    abc_class = models.CharField(max_length=1, choices=AbcClass.choices, blank=True, default="")

    class Meta:
        ordering = ["warehouse__code", "item__code"]
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "item"], name="uniq_item_warehouse_policy"),
            models.CheckConstraint(
                condition=(Q(min_qty__isnull=True) | Q(min_qty__gte=0))
                & (Q(max_qty__isnull=True) | Q(max_qty__gte=0))
                & (Q(reorder_point__isnull=True) | Q(reorder_point__gte=0))
                & (Q(reorder_qty__isnull=True) | Q(reorder_qty__gte=0)),
                name="item_policy_quantities_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(min_qty__isnull=True) | Q(max_qty__isnull=True) | Q(max_qty__gte=models.F("min_qty")),
                name="item_policy_max_at_least_min",
            ),
        ]
        indexes = [models.Index(fields=["organization", "item"], name="item_policy_org_item_idx")]

    def __str__(self) -> str:
        return f"{self.warehouse_id} {self.item_id}"


class ItemTypeWarehouseRule(BaseModel, OrgOwnedModel):
    """Whether a warehouse may hold a whole kind of item (4.2), e.g. no medicines in a ward store. A policy of the
    item itself wins over the rule of its type."""

    item_type = models.ForeignKey("masterdata.ItemType", on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="type_rules")
    is_allowed = models.BooleanField(default=True)

    class Meta:
        ordering = ["warehouse__code", "item_type__code"]
        constraints = [models.UniqueConstraint(fields=["warehouse", "item_type"], name="uniq_type_warehouse_rule")]

    def __str__(self) -> str:
        return f"{self.warehouse_id} {self.item_type_id}"
