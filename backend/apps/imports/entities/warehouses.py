"""Importable warehouses and locations (4.2). Both call the services of `apps.warehouses`, so the rules of the screens
(codes, tree depth, capacity needing its unit, status) and the audit trail hold for an import too.

A location row is identified by its warehouse and its **full code** (`A-01-R2-S3`): the last segment is the location's
code and the rest is the parent, which must exist (an earlier row of the same file will do: rows are carried out from
the top of the tree down). The four system locations are not imported or exported; they exist with the warehouse."""

# ruff: noqa: E501  (column and message tables)
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from django.db import connection

from apps.masterdata import selectors as masterdata_selectors
from apps.masterdata.models import CustomEntity
from apps.warehouses import selectors, services
from apps.warehouses.models import Location, OperationalStatus, Warehouse, WarehouseType
from core.accounts.models import User
from core.organizations.models import Organization, OrgUnit

from ..models import ImportEntity
from .base import CellError, Column, Context, Entity
from .masterdata import CODE, NAME_BN, NAME_EN, Master, custom_to_cells, load_units, number, text, yn

STATUSES = tuple(OperationalStatus.values)
LIVE_STATUSES = (OperationalStatus.ACTIVE, OperationalStatus.MAINTENANCE, OperationalStatus.BLOCKED)
STATUS = Column(
    "status", "Status", "অবস্থা", "enum", choices=STATUSES, example="ACTIVE",
    help_en="ACTIVE, MAINTENANCE, BLOCKED or INACTIVE (INACTIVE deactivates it)",
    help_bn="ACTIVE, MAINTENANCE, BLOCKED বা INACTIVE (INACTIVE হলে নিষ্ক্রিয়)",
)  # fmt: skip


class WarehouseEntity(Master):
    key = ImportEntity.WAREHOUSE
    label_en, label_bn = "Warehouses", "গুদাম"
    import_permissions = (services.WAREHOUSE_CREATE, services.WAREHOUSE_EDIT)
    export_permission = "warehouses.warehouse.view"
    allows_activation = False  # the status column says it (INACTIVE)
    custom_entity = CustomEntity.WAREHOUSE  # the organization's own warehouse fields are `cf.<code>` columns (4.4)
    keep_blank = ("status", "warehouse_type", "org_unit")
    queryset_fn = staticmethod(selectors.warehouses)
    create_fn = staticmethod(services.create_warehouse)
    update_fn = staticmethod(services.update_warehouse)
    active_fn = staticmethod(services.set_warehouse_active)
    lookup_name = "warehouse"

    def static_columns(self) -> list[Column]:
        return [
            Column("code", "Code", "কোড", "code", required=True, example="WH-A", help_en="Capital letters, digits . _ -", help_bn="বড় হাতের অক্ষর, সংখ্যা . _ -"),
            Column("name_en", "Name (English)", "নাম (ইংরেজি)", required=True, example="Central Store"),
            NAME_BN,
            Column("warehouse_type", "Type", "ধরন", "enum", choices=tuple(WarehouseType.values), example="CENTRAL", list_name="warehouse_type"),
            Column("org_unit", "Organization unit", "সাংগঠনিক ইউনিট", "ref", ref="org_unit", example="HO", list_name="org_unit", help_en="Decides who reaches the warehouse", help_bn="কারা গুদামটি দেখবে তা ঠিক করে"),
            STATUS,
            Column("address", "Address", "ঠিকানা"),
            Column("latitude", "Latitude", "অক্ষাংশ", "decimal", example="23.7104"),
            Column("longitude", "Longitude", "দ্রাঘিমাংশ", "decimal", example="90.4074"),
        ]  # fmt: skip

    def load_refs(self, ctx: Context) -> None:
        ctx.load("org_unit", ((u.code, u.pk) for u in OrgUnit.objects.for_org(ctx.organization)))

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {
            "warehouse_type": list(WarehouseType.values),
            "org_unit": list(
                OrgUnit.objects.for_org(organization).filter(is_active=True).values_list("code", flat=True)
            ),
        }

    def cells(self, ctx: Context, obj: Warehouse) -> dict[str, str]:
        return {
            "code": obj.code, "name_en": obj.name_en, "name_bn": obj.name_bn, "warehouse_type": obj.warehouse_type,
            "org_unit": ctx.code_of("org_unit", obj.org_unit_id), "status": obj.status, "address": obj.address,
            "latitude": number(obj.latitude), "longitude": number(obj.longitude),
        }  # fmt: skip

    def export_row(self, ctx: Context, obj: Warehouse) -> dict[str, str]:
        row = self.cells(ctx, obj)  # no `is_active` column: the status says it
        row.update(custom_to_cells(ctx, CustomEntity.WAREHOUSE, ctx.extra["custom"].get(obj.pk, {})))
        return row

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Any:
        warehouse = super().create(ctx, actor, {k: v for k, v in values.items() if k != "status"})
        if values.get("status") and values["status"] != OperationalStatus.ACTIVE:
            warehouse = services.set_warehouse_status(actor, warehouse, values["status"])
        return warehouse


# ---------------------------------------------------------------- locations
def _depth(full_code: str) -> int:
    return full_code.count("-")


class LocationEntity(Entity):
    key = ImportEntity.LOCATION
    label_en, label_bn = "Locations", "অবস্থান"
    import_permissions = (services.MANAGE_LOCATION,)
    export_permission = "warehouses.warehouse.view"
    allows_activation = False
    immutable = ("warehouse", "full_code")
    keep_blank = ("status", "is_pickable", "is_receivable", "name_en")

    def columns(self, organization: Organization) -> list[Column]:
        return [
            Column("warehouse", "Warehouse", "গুদাম", "ref", required=True, ref="warehouse", example="WH-A", list_name="warehouse"),
            Column("full_code", "Full code", "পূর্ণ কোড", "code", required=True, example="A-01-R2", help_en="Codes from the top joined by -; the parent must exist or come earlier in the file", help_bn="উপর থেকে কোডগুলো - দিয়ে যুক্ত; বাবা অবস্থান আগে থাকতে হবে"),
            Column("name_en", "Name (English)", "নাম (ইংরেজি)", example="Rack 2", help_en="Empty: the code", help_bn="ফাঁকা হলে কোড"),
            NAME_BN,
            Column("is_pickable", "Pickable", "তোলার যোগ্য", "bool", example="yes", help_en="yes or no", help_bn="হ্যাঁ বা না"),
            Column("is_receivable", "Receivable", "গ্রহণযোগ্য", "bool", example="yes", help_en="yes or no", help_bn="হ্যাঁ বা না"),
            Column("capacity_qty", "Capacity (quantity)", "ধারণক্ষমতা (পরিমাণ)", "decimal", example="500"),
            Column("capacity_uom", "Capacity unit", "ধারণক্ষমতার একক", "ref", ref="uom", example="PCS", list_name="uom", help_en="Needed with a quantity capacity", help_bn="পরিমাণ ধারণক্ষমতার সাথে আবশ্যক"),
            Column("capacity_weight", "Capacity (kg)", "ধারণক্ষমতা (কেজি)", "decimal", example="1200"),
            Column("capacity_volume", "Capacity (m³)", "ধারণক্ষমতা (ঘনমিটার)", "decimal", example="3.5"),
            STATUS,
        ]  # fmt: skip

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {
            "warehouse": list(Warehouse.objects.for_org(organization).values_list("code", flat=True)),
            "uom": list(masterdata_selectors.uoms(organization).filter(is_active=True).values_list("code", flat=True)),
        }

    def order(self, rows: list[dict[str, str]]) -> list[int]:
        """Parents before children: shallower full codes first (the file's order within a depth)."""
        return sorted(range(len(rows)), key=lambda i: (_depth((rows[i].get("full_code") or "").strip()), i))

    def begin(self, organization: Organization) -> Context:
        ctx = Context(organization)
        warehouses = list(Warehouse.objects.for_org(organization))
        ctx.load("warehouse", ((w.code, w.pk) for w in warehouses))
        ctx.extra["warehouses"] = {w.pk: w for w in warehouses}
        load_units(ctx)
        found: dict[tuple[str, str], Location] = {}
        for location in Location.objects.for_org(organization).select_related("capacity_uom"):
            found[(ctx.code_of("warehouse", location.warehouse_id), location.full_code)] = location
        ctx.extra["locations"] = found
        return ctx

    def prepare(self, ctx: Context, rows: list[dict[str, str]]) -> None:
        """Every location row locks its warehouse until the transaction ends, and an import is one transaction (the
        check, and an all-or-nothing commit). Two imports that reach the same warehouses in a different order would wait
        for each other, so the warehouses of the whole file are locked first, in the order of their ids. A row-by-row
        commit has a transaction per row and needs nothing here. (Phase 4 review.)"""
        if not connection.in_atomic_block:
            return
        known = ctx.forward["warehouse"]
        wanted = {known[code] for row in rows if (code := (row.get("warehouse") or "").strip()) in known}
        services.lock_warehouses(wanted)

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        return (values["warehouse"], values["full_code"])

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        return ctx.extra["locations"].get(key)

    def check_row(self, ctx: Context, values: dict[str, str], existing: Location | None) -> None:
        if existing is not None:
            if existing.system_type:
                raise CellError(
                    "full_code",
                    "system_location",
                    "A system location is made with the warehouse and is not imported.",
                    "সিস্টেম অবস্থান গুদামের সাথে তৈরি হয়; ইম্পোর্ট করা যায় না।",
                )
            return
        parent_code = values["full_code"].rpartition("-")[0]
        if parent_code and (values["warehouse"], parent_code) not in ctx.extra["locations"]:
            raise CellError(
                "full_code",
                "parent_missing",
                f"The parent location {parent_code} does not exist.",
                f"বাবা অবস্থান {parent_code} নেই।",
            )
        if values["full_code"] in {s.value for s in services.SYSTEM_LOCATIONS}:
            raise CellError(
                "full_code",
                "system_location",
                "This code is kept for a system location.",
                "এই কোডটি সিস্টেম অবস্থানের জন্য সংরক্ষিত।",
            )

    def export_row(self, ctx: Context, obj: Location) -> dict[str, str]:
        return {
            "warehouse": ctx.code_of("warehouse", obj.warehouse_id), "full_code": obj.full_code,
            "name_en": obj.name_en, "name_bn": obj.name_bn, "is_pickable": yn(obj.is_pickable),
            "is_receivable": yn(obj.is_receivable), "capacity_qty": number(obj.capacity_qty),
            "capacity_uom": ctx.code_of("uom", obj.capacity_uom_id), "capacity_weight": number(obj.capacity_weight),
            "capacity_volume": number(obj.capacity_volume), "status": obj.status,
        }  # fmt: skip

    def _data(self, ctx: Context, values: dict[str, str], keys: tuple[str, ...] | list[str]) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for key in keys:
            raw = values.get(key, "")
            if key in ("name_en", "name_bn"):
                data[key] = raw
            elif key in ("is_pickable", "is_receivable"):
                data[key] = raw == "yes"
            elif key in ("capacity_qty", "capacity_weight", "capacity_volume"):
                data[key] = raw or None
            elif key == "capacity_uom":
                data[key] = ctx.find("uom", raw, key) if raw else None
        return data

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Location:
        warehouse = ctx.extra["warehouses"][ctx.find("warehouse", values["warehouse"], "warehouse")]
        parent_code, _, code = values["full_code"].rpartition("-")
        data = self._data(ctx, values, [k for k, v in values.items() if v != ""])
        data["code"] = code
        if parent_code:
            data["parent"] = ctx.extra["locations"][(values["warehouse"], parent_code)].pk
        location = services.create_location(actor, warehouse, data)
        if values.get("status") and values["status"] != OperationalStatus.ACTIVE:
            location = services.set_location_status(actor, location, values["status"])
        return location

    def change(self, ctx: Context, actor: User, obj: Location, values: dict[str, str], changed: tuple[str, ...]) -> Any:
        data = self._data(ctx, values, [k for k in changed if k != "status"])
        if data:
            obj = services.update_location(actor, obj, data)
        if "status" in changed and values.get("status"):
            obj = services.set_location_status(actor, obj, values["status"])
        return obj

    def after_create(self, ctx: Context, obj: Location, values: dict[str, str]) -> None:
        ctx.extra["locations"][(values["warehouse"], obj.full_code)] = obj

    def export_objects(self, organization: Organization, ctx: Context) -> Iterator[Location]:
        rows = [loc for loc in ctx.extra["locations"].values() if not loc.system_type]
        yield from sorted(rows, key=lambda loc: (ctx.code_of("warehouse", loc.warehouse_id), loc.full_code))

    def set_active(self, actor: User, obj: Any, active: bool) -> Any:
        return services.set_location_active(actor, obj, active)


ENTITIES: dict[str, Entity] = {e.key: e for e in (WarehouseEntity(), LocationEntity())}
__all__ = ["CODE", "ENTITIES", "NAME_EN", "text"]
