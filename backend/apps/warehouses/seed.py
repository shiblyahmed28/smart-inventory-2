"""Demo warehouses (4.2): WH-A Central Store and WH-C Sylhet Site under Head Office, WH-B Chattogram Depot under the
Chattogram Region, each with a small location tree (Zone > Aisle > Rack > Shelf, e.g. A-01-R2-S3), and a few item
policies for WH-A. The role assignments that name them (Abul, Moinal, Hossain, Kamrul, Sumi, the guard; Nazrul through
Head Office) are seeded by the rbac seeder, which runs after this one. Idempotent: found by code, left alone."""

from __future__ import annotations

from typing import Any

from apps.masterdata import selectors as masterdata_selectors
from core.common.seeding import SeedContext, SeedResult, seeder
from core.organizations.models import Organization, OrgUnit
from core.rbac import services as rbac_services

from . import services
from .models import ItemTypeWarehouseRule, ItemWarehousePolicy, Location, LocationLevel, Warehouse, WarehouseType

DEMO_ORGANIZATION = "SPECTRUM-DEMO"

# code, name_en, name_bn, type, unit code, address, zones, aisles, racks, shelves
WAREHOUSES = (
    ("WH-A", "Central Store", "কেন্দ্রীয় স্টোর", WarehouseType.CENTRAL, "HO", "Motijheel, Dhaka", ("A", "B"), 2, 3, 3),
    ("WH-B", "Chattogram Depot", "চট্টগ্রাম ডিপো", WarehouseType.DEPOT, "CTG", "Agrabad, Chattogram", ("A",), 1, 2, 2),
    ("WH-C", "Sylhet Site", "সিলেট সাইট স্টোর", WarehouseType.SITE, "HO", "Zindabazar, Sylhet", ("A",), 1, 1, 2),
)  # fmt: skip
POLICY_ITEMS = 6  # the first items by SKU get a policy in WH-A


def _tree(warehouse: Warehouse, zones: tuple[str, ...], aisles: int, racks: int, shelves: int) -> int:
    made = 0
    for zone_code in zones:
        zone = Location.objects.filter(warehouse=warehouse, full_code=zone_code).first()
        if zone is None:
            zone = services.create_location(
                None, warehouse, {"code": zone_code, "name_en": f"Zone {zone_code}", "name_bn": f"জোন {zone_code}"}
            )
            made += 1
        spec: list[dict[str, Any]] = [
            {"prefix": "", "start": 1, "end": aisles, "width": 2},
            {"prefix": "R", "start": 1, "end": racks},
            {"prefix": "S", "start": 1, "end": shelves},
        ]
        made += len(
            services.bulk_create_locations(None, warehouse, parent_id=zone.pk, levels=spec, skip_existing=True).created
        )
    return made


def _policies(organization: Organization, warehouse: Warehouse) -> int:
    made = 0
    location = Location.objects.filter(warehouse=warehouse, full_code="A-01-R1-S1").first()
    items = masterdata_selectors.items(organization).filter(is_active=True).order_by("code")[:POLICY_ITEMS]
    for number, item in enumerate(items):
        if ItemWarehousePolicy.objects.filter(warehouse=warehouse, item=item).exists():
            continue
        services.create_item_policy(
            None,
            warehouse,
            {
                "item": item.pk, "min_qty": "20", "max_qty": "200", "reorder_point": "50", "reorder_qty": "100",
                "lead_time_days": 7 + number, "abc_class": "ABC"[number % 3],
                "default_location": location.pk if location else None,
            },
        )  # fmt: skip
        made += 1
    return made


def _reset(ctx: SeedContext) -> int:
    demo = Warehouse.objects.filter(organization__code=DEMO_ORGANIZATION)
    removed = rbac_services.clear_warehouse_lists(list(demo.values_list("pk", flat=True)))
    removed += ItemWarehousePolicy.objects.filter(warehouse__in=demo).delete()[0]
    removed += ItemTypeWarehouseRule.objects.filter(warehouse__in=demo).delete()[0]
    for location in Location.objects.filter(warehouse__in=demo).order_by("-path"):  # children first: parent is PROTECT
        removed += location.delete()[0]
    removed += LocationLevel.objects.filter(organization__code=DEMO_ORGANIZATION).delete()[0]
    return removed + demo.delete()[0]


@seeder("warehouses", order=38, reset=_reset)
def seed_warehouses(ctx: SeedContext) -> SeedResult:
    organization = Organization.objects.filter(code=DEMO_ORGANIZATION).first()
    if organization is None:
        return SeedResult()
    created = existing = 0
    for code, name_en, name_bn, kind, unit_code, address, zones, aisles, racks, shelves in WAREHOUSES:
        unit = OrgUnit.objects.for_org(organization).filter(code=unit_code).first()
        warehouse = Warehouse.objects.for_org(organization).filter(code=code).first()
        if warehouse is None:
            warehouse = services.create_warehouse(
                None,
                organization,
                {
                    "code": code, "name_en": name_en, "name_bn": name_bn, "warehouse_type": kind, "address": address,
                    "org_unit": unit.pk if unit else None,
                },
            )  # fmt: skip
            created += 1
        else:
            existing += 1
        created += _tree(warehouse, zones, aisles, racks, shelves)
        if code == "WH-A":
            created += _policies(organization, warehouse)
    return SeedResult(created=created, existing=existing)
