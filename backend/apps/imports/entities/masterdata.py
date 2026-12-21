"""The importable master data: units, conversions, categories, item types, brands, manufacturers, items, suppliers
and parties. Each calls the services of `apps.masterdata`, so the rules and the audit trail are those of the screens."""

# ruff: noqa: E501  (column and message tables)
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

from apps.masterdata import selectors, services
from apps.masterdata.models import (
    UOM,
    Category,
    CustomEntity,
    CustomFieldDefinition,
    FieldType,
    Item,
    Party,
    RefEntity,
    Supplier,
    UOMConversion,
)
from core.accounts.models import User
from core.organizations.models import Organization

from ..models import ImportEntity
from .base import CellError, Column, Context, Entity

IS_ACTIVE = Column("is_active", "Active", "সক্রিয়", "bool", example="yes", help_en="yes or no", help_bn="হ্যাঁ বা না")
NAME_EN = Column("name_en", "Name (English)", "নাম (ইংরেজি)", required=True, example="Paper")
NAME_BN = Column("name_bn", "Name (Bangla)", "নাম (বাংলা)", example="কাগজ")
TRACKING = ("BULK", "LOT", "SERIALIZED")
UOM_CLASSES = ("COUNT", "WEIGHT", "LENGTH", "VOLUME", "AREA", "TIME", "OTHER")
# Parties made of a user or an employee exist because of that record; they are not imported (D-048).
PARTY_TYPES = ("DEPARTMENT", "OFFICE", "EXTERNAL_PERSON", "CONTRACTOR", "ORGANIZATION", "CUSTOMER", "OTHER")


def yn(value: bool | None) -> str:
    return "" if value is None else ("yes" if value else "no")


def text(value: Any) -> str:
    return "" if value is None else str(value)


def number(value: Any) -> str:
    """A decimal as the canonical text (no trailing zeros)."""
    if value is None:
        return ""
    from decimal import Decimal

    return format(Decimal(str(value)).normalize(), "f")


# ---------------------------------------------------------------- shared lookups
def load_units(ctx: Context) -> None:
    ctx.load("uom", ((u.code, u.pk) for u in selectors.uoms(ctx.organization)))


def load_categories(ctx: Context) -> None:
    """Category paths by codes (`ELECTRICAL/CABLES`), all of them, active or not."""
    rows = list(selectors.categories(ctx.organization))
    by_id = {c.pk: c for c in rows}

    def path_of(category: Category) -> str:
        parts: list[str] = []
        node: Category | None = category
        while node is not None:
            parts.append(node.code)
            node = by_id.get(node.parent_id) if node.parent_id else None
        return "/".join(reversed(parts))

    ctx.load("category", ((path_of(c), c.pk) for c in rows))
    ctx.extra["categories"] = {c.code: c for c in rows}


def load_codes(ctx: Context, name: str, queryset: Any) -> None:
    ctx.load(name, ((row.code, row.pk) for row in queryset))


def load_items(ctx: Context) -> None:
    if "item" not in ctx.forward:
        load_codes(ctx, "item", selectors.items(ctx.organization))


# ---------------------------------------------------------------- custom field columns
CF_KINDS: dict[str, str] = {
    FieldType.TEXT: "text", FieldType.NUMBER: "decimal", FieldType.DATE: "date", FieldType.BOOL: "bool",
    FieldType.CHOICE: "text", FieldType.MULTI: "multi", FieldType.REF: "text",
}  # fmt: skip
CF_REF_LOOKUP: dict[str, str] = {
    RefEntity.ITEM: "item", RefEntity.CATEGORY: "category", RefEntity.BRAND: "brand",
    RefEntity.MANUFACTURER: "manufacturer",
}  # fmt: skip
CF_PREFIX = "cf."


def custom_columns(organization: Organization, entity: str) -> list[Column]:
    definitions = selectors.custom_fields(organization).filter(entity=entity, is_active=True).order_by("sort_order")
    columns = []
    for d in definitions:
        kind = CF_KINDS[d.data_type]
        help_en = {
            "CHOICE": "One of: " + ", ".join(c["value"] for c in d.choices),
            "MULTI": "Values from: " + ", ".join(c["value"] for c in d.choices) + " (separate with |)",
            "REF": f"The code of the {d.ref_entity.lower()}",
        }.get(d.data_type, "")
        columns.append(
            Column(f"{CF_PREFIX}{d.code}", d.label_en, d.label_bn or d.label_en, kind, help_en=help_en, help_bn=help_en)
        )
    return columns


def custom_definitions(ctx: Context, entity: str) -> dict[str, CustomFieldDefinition]:
    cache = ctx.extra.setdefault("definitions", {})
    if entity not in cache:
        found = selectors.custom_fields(ctx.organization).filter(entity=entity, is_active=True)
        cache[entity] = {d.code: d for d in found}
        for d in cache[entity].values():
            if d.data_type == FieldType.REF:
                lookup = CF_REF_LOOKUP[d.ref_entity]
                if lookup == "item":
                    load_items(ctx)
                elif lookup == "category" and "category" not in ctx.forward:
                    load_categories(ctx)
                elif lookup in ("brand", "manufacturer") and lookup not in ctx.forward:
                    queryset = selectors.brands if lookup == "brand" else selectors.manufacturers
                    load_codes(ctx, lookup, queryset(ctx.organization))
    return cache[entity]


def custom_to_service(
    ctx: Context, entity: str, values: dict[str, str], keys: tuple[str, ...] | list[str]
) -> dict[str, Any]:
    """`{code: value}` for the `cf.<code>` cells among `keys`, in the form the services take. A blank clears the value."""
    definitions = custom_definitions(ctx, entity)
    out: dict[str, Any] = {}
    for key in keys:
        if not key.startswith(CF_PREFIX):
            continue
        code = key[len(CF_PREFIX) :]
        definition = definitions.get(code)
        raw = values.get(key, "")
        if definition is None:
            raise CellError(key, "unknown_field", "This custom field no longer exists.", "এই কাস্টম ঘরটি আর নেই।")
        if raw == "":
            out[code] = None
        elif definition.data_type == FieldType.BOOL:
            out[code] = raw == "yes"
        elif definition.data_type == FieldType.MULTI:
            out[code] = raw.split("|")
        elif definition.data_type == FieldType.REF:
            out[code] = str(ctx.find(CF_REF_LOOKUP[definition.ref_entity], raw.upper(), key))
        else:
            out[code] = raw
    return out


def custom_to_cells(ctx: Context, entity: str, stored: dict[str, Any]) -> dict[str, str]:
    definitions = custom_definitions(ctx, entity)
    cells: dict[str, str] = {}
    for code, definition in definitions.items():
        value = stored.get(code)
        cell = ""
        if value is None:
            cell = ""
        elif definition.data_type == FieldType.BOOL:
            cell = yn(bool(value))
        elif definition.data_type == FieldType.MULTI:
            cell = "|".join(value)
        elif definition.data_type == FieldType.NUMBER:
            cell = number(value)
        elif definition.data_type == FieldType.REF:
            cell = ctx.code_of(CF_REF_LOOKUP[definition.ref_entity], uuid.UUID(str(value)))
        else:
            cell = str(value)
        cells[f"{CF_PREFIX}{code}"] = cell
    return cells


# ---------------------------------------------------------------- the generic "master with a code"
class Master(Entity):
    """A master row identified by its code. Subclasses give the columns, how a row is read back for comparison
    (`export_row`), and the service functions."""

    immutable: tuple[str, ...] = ("code",)
    keep_blank: tuple[str, ...] = ("is_active",)
    custom_entity: str | None = None
    refs: dict[str, str] = {}  # column key -> lookup name, for ref columns
    create_fn: Callable[..., Any]
    update_fn: Callable[..., Any]
    active_fn: Callable[..., Any]
    queryset_fn: Callable[[Organization], Any]
    lookup_name = ""  # the Context list this master's own codes live in, if other entities refer to it

    def static_columns(self) -> list[Column]:
        raise NotImplementedError

    def columns(self, organization: Organization) -> list[Column]:
        cols = self.static_columns()
        return cols + custom_columns(organization, self.custom_entity) if self.custom_entity else cols

    def load_refs(self, ctx: Context) -> None:
        """Fill the lookups this entity's reference columns need."""

    def begin(self, organization: Organization) -> Context:
        ctx = Context(organization)
        self.load_refs(ctx)
        ctx.extra["objects"] = {row.code: row for row in type(self).queryset_fn(organization)}
        if self.custom_entity:
            custom_definitions(ctx, self.custom_entity)
            ctx.extra["custom"] = selectors.custom_values_for(ctx.extra["objects"].values(), self.custom_entity)
        return ctx

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        return (values["code"],)

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        return ctx.extra["objects"].get(key[0])

    def to_data(self, ctx: Context, values: dict[str, str], keys: list[str]) -> dict[str, Any]:
        """The service body for the given columns."""
        by_key = {c.key: c for c in self.static_columns()}
        data: dict[str, Any] = {}
        for key in keys:
            column = by_key.get(key)
            if column is None or key in ("is_active", "code") or key.startswith(CF_PREFIX):
                continue
            raw = values.get(key, "")
            if column.kind == "bool":
                data[key] = raw == "yes"
            elif column.kind == "int":
                data[key] = int(raw) if raw else None
            elif column.kind == "decimal":
                data[key] = raw or None
            elif column.kind == "ref":
                data[key] = ctx.find(column.ref, raw, key) if raw else None
            else:
                data[key] = raw
        if self.custom_entity:
            custom = custom_to_service(ctx, self.custom_entity, values, keys)
            if custom:
                data["custom_fields"] = custom
        return data

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Any:
        # a blank cell on a new row means "not given": the service applies its default
        keys = [k for k, v in values.items() if v != "" or k.startswith(CF_PREFIX)]
        data = self.to_data(ctx, values, keys)
        data = {k: v for k, v in data.items() if v is not None or k == "custom_fields"}
        if "code" in values:
            data["code"] = values["code"]
        obj = type(self).create_fn(actor, ctx.organization, data)
        if values.get("is_active") == "no":
            type(self).active_fn(actor, obj, False)
        return obj

    def change(self, ctx: Context, actor: User, obj: Any, values: dict[str, str], changed: tuple[str, ...]) -> Any:
        data = self.to_data(ctx, values, list(changed))
        if data:
            obj = type(self).update_fn(actor, obj, data)
        if "is_active" in changed:
            obj = type(self).active_fn(actor, obj, values["is_active"] == "yes")
        return obj

    def after_create(self, ctx: Context, obj: Any, values: dict[str, str]) -> None:
        ctx.extra["objects"][obj.code] = obj
        if self.lookup_name:
            ctx.add(self.lookup_name, obj.code, obj.pk)

    def export_objects(self, organization: Organization, ctx: Context) -> Iterator[Any]:
        yield from sorted(ctx.extra["objects"].values(), key=lambda row: row.code)

    def cells(self, ctx: Context, obj: Any) -> dict[str, str]:
        raise NotImplementedError

    def export_row(self, ctx: Context, obj: Any) -> dict[str, str]:
        row = self.cells(ctx, obj)
        row["is_active"] = yn(obj.is_active)
        if self.custom_entity:
            row.update(custom_to_cells(ctx, self.custom_entity, ctx.extra["custom"].get(obj.pk, {})))
        return row

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {}


CODE = Column(
    "code",
    "Code",
    "কোড",
    "code",
    required=True,
    example="PCS",
    help_en="Capital letters, digits . _ -",
    help_bn="বড় হাতের অক্ষর, সংখ্যা . _ -",
)


class UomEntity(Master):
    key = ImportEntity.UOM
    label_en, label_bn = "Units of measure", "পরিমাপের একক"
    import_permissions = (services.MANAGE_UOM,)
    lookup_name = "uom"
    queryset_fn = staticmethod(selectors.uoms)
    create_fn = staticmethod(services.create_uom)
    update_fn = staticmethod(services.update_uom)
    active_fn = staticmethod(services.set_uom_active)
    keep_blank = ("is_active", "decimals_allowed")

    def static_columns(self) -> list[Column]:
        return [
            CODE, NAME_EN, NAME_BN,
            Column("symbol", "Symbol", "চিহ্ন", example="pcs"),
            Column("uom_class", "Class", "শ্রেণি", "enum", required=True, choices=UOM_CLASSES, example="COUNT", list_name="uom_class"),
            Column("decimals_allowed", "Allows decimals", "দশমিক চলবে", "bool", example="no"),
            IS_ACTIVE,
        ]  # fmt: skip

    def cells(self, ctx: Context, obj: UOM) -> dict[str, str]:
        return {
            "code": obj.code, "name_en": obj.name_en, "name_bn": obj.name_bn, "symbol": obj.symbol,
            "uom_class": obj.uom_class, "decimals_allowed": yn(obj.decimals_allowed),
        }  # fmt: skip

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {"uom_class": list(UOM_CLASSES)}


class ItemTypeEntity(Master):
    key = ImportEntity.ITEM_TYPE
    label_en, label_bn = "Item types", "পণ্যের ধরন"
    import_permissions = (services.MANAGE_CATEGORY,)
    lookup_name = "item_type"
    queryset_fn = staticmethod(selectors.item_types)
    create_fn = staticmethod(services.create_item_type)
    update_fn = staticmethod(services.update_item_type)
    active_fn = staticmethod(services.set_item_type_active)
    keep_blank = ("is_active", "default_tracking_mode", "is_returnable_default")

    def static_columns(self) -> list[Column]:
        return [
            CODE, NAME_EN, NAME_BN,
            Column("default_tracking_mode", "Tracking mode", "ট্র্যাকিং পদ্ধতি", "enum", choices=TRACKING, example="BULK", list_name="tracking"),
            Column("default_uom", "Default unit", "ডিফল্ট একক", "ref", ref="uom", example="PCS", list_name="uom"),
            Column("default_category", "Default category", "ডিফল্ট ক্যাটাগরি", "ref", ref="category", example="STATIONERY", list_name="category"),
            Column("is_returnable_default", "Returnable", "ফেরতযোগ্য", "bool", example="no"),
            Column("sku_prefix", "SKU prefix", "এসকেইউ উপসর্গ", example="CON"),
            IS_ACTIVE,
        ]  # fmt: skip

    def load_refs(self, ctx: Context) -> None:
        load_units(ctx)
        load_categories(ctx)

    def cells(self, ctx: Context, obj: Any) -> dict[str, str]:
        return {
            "code": obj.code, "name_en": obj.name_en, "name_bn": obj.name_bn,
            "default_tracking_mode": obj.default_tracking_mode, "default_uom": ctx.code_of("uom", obj.default_uom_id),
            "default_category": ctx.code_of("category", obj.default_category_id),
            "is_returnable_default": yn(obj.is_returnable_default), "sku_prefix": obj.sku_prefix,
        }  # fmt: skip

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {"tracking": list(TRACKING)}


class PartnerEntity(Master):
    """Brands and manufacturers have the same shape."""

    keep_blank = ("is_active",)

    def static_columns(self) -> list[Column]:
        return [CODE, NAME_EN, NAME_BN, Column("country", "Country", "দেশ", example="Bangladesh"), IS_ACTIVE]

    def cells(self, ctx: Context, obj: Any) -> dict[str, str]:
        return {"code": obj.code, "name_en": obj.name_en, "name_bn": obj.name_bn, "country": obj.country}


class BrandEntity(PartnerEntity):
    key = ImportEntity.BRAND
    label_en, label_bn = "Brands", "ব্র্যান্ড"
    import_permissions = (services.MANAGE_CATEGORY,)
    lookup_name = "brand"
    queryset_fn = staticmethod(selectors.brands)
    create_fn = staticmethod(services.create_brand)
    update_fn = staticmethod(services.update_brand)
    active_fn = staticmethod(services.set_brand_active)


class ManufacturerEntity(PartnerEntity):
    key = ImportEntity.MANUFACTURER
    label_en, label_bn = "Manufacturers", "প্রস্তুতকারক"
    import_permissions = (services.MANAGE_CATEGORY,)
    lookup_name = "manufacturer"
    queryset_fn = staticmethod(selectors.manufacturers)
    create_fn = staticmethod(services.create_manufacturer)
    update_fn = staticmethod(services.update_manufacturer)
    active_fn = staticmethod(services.set_manufacturer_active)


class SupplierEntity(Master):
    key = ImportEntity.SUPPLIER
    label_en, label_bn = "Suppliers", "সরবরাহকারী"
    import_permissions = (services.MANAGE_SUPPLIER,)
    export_permission = "masterdata.supplier.view"
    custom_entity = CustomEntity.SUPPLIER
    queryset_fn = staticmethod(selectors.suppliers)
    create_fn = staticmethod(services.create_supplier)
    update_fn = staticmethod(services.update_supplier)
    active_fn = staticmethod(services.set_supplier_active)

    def static_columns(self) -> list[Column]:
        return [
            CODE, NAME_EN, NAME_BN,
            Column("contact_person", "Contact person", "যোগাযোগকারী"),
            Column("phone", "Phone", "ফোন"), Column("mobile", "Mobile", "মোবাইল"),
            Column("email", "E-mail", "ই-মেইল"), Column("address", "Address", "ঠিকানা"),
            Column("tin", "TIN", "টিআইএন"), Column("bin_no", "BIN", "বিআইএন"),
            Column("rating", "Rating (1-5)", "রেটিং (১-৫)", "int", example="4"),
            IS_ACTIVE,
        ]  # fmt: skip

    def cells(self, ctx: Context, obj: Supplier) -> dict[str, str]:
        return {
            "code": obj.code, "name_en": obj.name_en, "name_bn": obj.name_bn, "contact_person": obj.contact_person,
            "phone": obj.phone, "mobile": obj.mobile, "email": obj.email, "address": obj.address, "tin": obj.tin,
            "bin_no": obj.bin_no, "rating": text(obj.rating),
        }  # fmt: skip


# ---------------------------------------------------------------- categories
class CategoryEntity(Entity):
    key = ImportEntity.CATEGORY
    label_en, label_bn = "Categories", "ক্যাটাগরি"
    import_permissions = (services.MANAGE_CATEGORY,)
    immutable = ("path",)
    keep_blank = ("is_active",)

    def columns(self, organization: Organization) -> list[Column]:
        return [
            Column("path", "Path", "পথ", "path", required=True, example="STATIONERY/PAPER",
                   help_en="Codes from the top, separated by /. The parent must exist (or come earlier in the file).",
                   help_bn="উপর থেকে কোডগুলো / দিয়ে আলাদা করে লিখুন। মূল ক্যাটাগরি আগে থেকে থাকতে হবে বা ফাইলে আগে আসতে হবে।"),
            NAME_EN, NAME_BN,
            Column("sku_prefix", "SKU prefix", "এসকেইউ উপসর্গ", example="PAP"),
            IS_ACTIVE,
        ]  # fmt: skip

    def order(self, rows: list[dict[str, str]]) -> list[int]:
        depth = [len([p for p in r.get("path", "").split("/") if p.strip()]) for r in rows]
        return sorted(range(len(rows)), key=lambda i: (depth[i], i))  # parents first

    def begin(self, organization: Organization) -> Context:
        ctx = Context(organization)
        load_categories(ctx)
        return ctx

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        return (values["path"].rsplit("/", 1)[-1],)

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        return ctx.extra["categories"].get(key[0])

    def check_row(self, ctx: Context, values: dict[str, str], existing: Category | None) -> None:
        path = values["path"]
        parent = path.rpartition("/")[0]
        if existing is not None:
            if ctx.code_of("category", existing.pk) != path:
                raise CellError(
                    "path",
                    "moved",
                    "This category is somewhere else in the tree. Move it on the Categories screen.",
                    "ক্যাটাগরিটি গাছের অন্য জায়গায় আছে। ক্যাটাগরি পাতায় সরান।",
                )
        elif parent and parent not in ctx.forward["category"]:
            raise CellError(
                "path", "parent_not_found", f"The parent {parent} does not exist.", f"মূল ক্যাটাগরি {parent} নেই।"
            )

    def export_row(self, ctx: Context, obj: Category) -> dict[str, str]:
        return {
            "path": ctx.code_of("category", obj.pk), "name_en": obj.name_en, "name_bn": obj.name_bn,
            "sku_prefix": obj.sku_prefix, "is_active": yn(obj.is_active),
        }  # fmt: skip

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Category:
        path = values["path"]
        parent = path.rpartition("/")[0]
        data: dict[str, Any] = {"code": path.rsplit("/", 1)[-1], "name_en": values["name_en"], "name_bn": values.get("name_bn", ""),
                                "sku_prefix": values.get("sku_prefix", "")}  # fmt: skip
        if parent:
            data["parent"] = ctx.forward["category"][parent]
        category = services.create_category(actor, ctx.organization, data)
        if values.get("is_active") == "no":
            services.set_category_active(actor, category, False)
        return category

    def change(
        self, ctx: Context, actor: User, obj: Category, values: dict[str, str], changed: tuple[str, ...]
    ) -> Category:
        data = {k: values[k] for k in changed if k in ("name_en", "name_bn", "sku_prefix")}
        if data:
            obj = services.update_category(actor, obj, data)
        if "is_active" in changed:
            obj = services.set_category_active(actor, obj, values["is_active"] == "yes")
        return obj

    def after_create(self, ctx: Context, obj: Category, values: dict[str, str]) -> None:
        ctx.extra["categories"][obj.code] = obj
        ctx.add("category", values["path"], obj.pk)

    def export_objects(self, organization: Organization, ctx: Context) -> Iterator[Category]:
        yield from sorted(ctx.extra["categories"].values(), key=lambda c: ctx.code_of("category", c.pk))

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {}


# ---------------------------------------------------------------- unit conversions
class ConversionEntity(Entity):
    key = ImportEntity.CONVERSION
    label_en, label_bn = "Unit conversions", "এককের রূপান্তর"
    import_permissions = (services.MANAGE_UOM,)
    immutable = ("from_uom", "to_uom", "item")
    keep_blank = ("is_active",)

    def columns(self, organization: Organization) -> list[Column]:
        return [
            Column("from_uom", "From unit", "যে একক থেকে", "ref", required=True, ref="uom", example="BOX", list_name="uom"),
            Column("to_uom", "To unit", "যে এককে", "ref", required=True, ref="uom", example="PCS", list_name="uom"),
            Column("factor", "Factor", "গুণক", "decimal", required=True, example="12", help_en="1 from-unit = this many to-units", help_bn="১ \"থেকে\" একক = এতগুলো \"এককে\""),
            Column("item", "Item SKU", "পণ্যের এসকেইউ", "code", example="", help_en="Leave empty for a rule that applies to every item", help_bn="সব পণ্যের জন্য প্রযোজ্য নিয়মে ফাঁকা রাখুন"),
            IS_ACTIVE,
        ]  # fmt: skip

    def begin(self, organization: Organization) -> Context:
        ctx = Context(organization)
        load_units(ctx)
        load_items(ctx)
        rules = {}
        for rule in selectors.conversions(organization):
            rules[
                (
                    ctx.code_of("uom", rule.from_uom_id),
                    ctx.code_of("uom", rule.to_uom_id),
                    ctx.code_of("item", rule.item_id),
                )
            ] = rule
        ctx.extra["rules"] = rules
        return ctx

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        return (values["from_uom"], values["to_uom"], values.get("item", ""))

    def check_row(self, ctx: Context, values: dict[str, str], existing: Any) -> None:
        if values.get("item"):
            ctx.find("item", values["item"], "item")

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        return ctx.extra["rules"].get(key)

    def export_row(self, ctx: Context, obj: UOMConversion) -> dict[str, str]:
        return {
            "from_uom": ctx.code_of("uom", obj.from_uom_id), "to_uom": ctx.code_of("uom", obj.to_uom_id),
            "factor": number(obj.factor), "item": ctx.code_of("item", obj.item_id), "is_active": yn(obj.is_active),
        }  # fmt: skip

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> UOMConversion:
        data: dict[str, Any] = {
            "from_uom": ctx.find("uom", values["from_uom"], "from_uom"), "to_uom": ctx.find("uom", values["to_uom"], "to_uom"),
            "factor": values["factor"],
        }  # fmt: skip
        if values.get("item"):
            data["item"] = ctx.find("item", values["item"], "item")
        rule = services.create_conversion(actor, ctx.organization, data)
        if values.get("is_active") == "no":
            services.set_conversion_active(actor, rule, False)
        return rule

    def change(
        self, ctx: Context, actor: User, obj: UOMConversion, values: dict[str, str], changed: tuple[str, ...]
    ) -> Any:
        if "factor" in changed:
            obj = services.update_conversion(actor, obj, {"factor": values["factor"]})
        if "is_active" in changed:
            obj = services.set_conversion_active(actor, obj, values["is_active"] == "yes")
        return obj

    def after_create(self, ctx: Context, obj: UOMConversion, values: dict[str, str]) -> None:
        ctx.extra["rules"][(values["from_uom"], values["to_uom"], values.get("item", ""))] = obj

    def export_objects(self, organization: Organization, ctx: Context) -> Iterator[UOMConversion]:
        yield from sorted(
            ctx.extra["rules"].values(),
            key=lambda r: (
                ctx.code_of("uom", r.from_uom_id),
                ctx.code_of("uom", r.to_uom_id),
                ctx.code_of("item", r.item_id),
            ),
        )

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {}


# ---------------------------------------------------------------- items
class ItemEntity(Master):
    key = ImportEntity.ITEM
    label_en, label_bn = "Items", "পণ্য"
    import_permissions = (services.ITEM_CREATE, services.ITEM_EDIT)
    custom_entity = CustomEntity.ITEM
    immutable = ("sku",)
    keep_blank = ("is_active", "base_uom", "purchase_uom", "issue_uom", "tracking_mode", "is_returnable")
    queryset_fn = staticmethod(selectors.items)
    create_fn = staticmethod(services.create_item)
    update_fn = staticmethod(services.update_item)
    active_fn = staticmethod(services.set_item_active)

    def static_columns(self) -> list[Column]:
        return [
            Column("sku", "SKU", "এসকেইউ", "code", example="PAP-00001", help_en="Leave empty on a new item to get the next number", help_bn="নতুন পণ্যে ফাঁকা রাখলে পরের নম্বর বসবে"),
            Column("legacy_code", "Old code", "পুরোনো কোড", example="PL 40-112-0087", help_en="Finds an existing item when the SKU is empty", help_bn="এসকেইউ ফাঁকা থাকলে এই কোড দিয়ে পণ্য খোঁজা হয়"),
            NAME_EN, NAME_BN,
            Column("description", "Description", "বিবরণ"),
            Column("category", "Category", "ক্যাটাগরি", "ref", required=True, ref="category", example="STATIONERY/PAPER", list_name="category"),
            Column("item_type", "Item type", "পণ্যের ধরন", "ref", required=True, ref="item_type", example="CONSUMABLE", list_name="item_type"),
            Column("brand", "Brand", "ব্র্যান্ড", "ref", ref="brand", list_name="brand"),
            Column("manufacturer", "Manufacturer", "প্রস্তুতকারক", "ref", ref="manufacturer", list_name="manufacturer"),
            Column("base_uom", "Base unit", "মূল একক", "ref", ref="uom", example="PCS", list_name="uom", help_en="Empty: the item type's unit", help_bn="ফাঁকা: পণ্যের ধরনের একক"),
            Column("purchase_uom", "Purchase unit", "ক্রয়ের একক", "ref", ref="uom", list_name="uom"),
            Column("issue_uom", "Issue unit", "প্রদানের একক", "ref", ref="uom", list_name="uom"),
            Column("tracking_mode", "Tracking mode", "ট্র্যাকিং পদ্ধতি", "enum", choices=TRACKING, example="BULK", list_name="tracking"),
            Column("is_returnable", "Returnable", "ফেরতযোগ্য", "bool", example="no"),
            Column("shelf_life_days", "Shelf life (days)", "মেয়াদকাল (দিন)", "int"),
            Column("standard_cost", "Standard cost", "মানক খরচ", "decimal", example="450"),
            Column("hs_code", "HS code", "এইচএস কোড"),
            IS_ACTIVE,
        ]  # fmt: skip

    def load_refs(self, ctx: Context) -> None:
        load_units(ctx)
        load_categories(ctx)
        load_codes(ctx, "item_type", selectors.item_types(ctx.organization))
        load_codes(ctx, "brand", selectors.brands(ctx.organization))
        load_codes(ctx, "manufacturer", selectors.manufacturers(ctx.organization))

    def begin(self, organization: Organization) -> Context:
        ctx = super().begin(organization)
        ctx.extra["by_legacy"] = {i.legacy_code: i for i in ctx.extra["objects"].values() if i.legacy_code}
        return ctx

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        if values.get("sku"):
            return ("sku", values["sku"])
        if values.get("legacy_code"):
            return ("legacy", values["legacy_code"])
        return ("", "")  # a new item without a number: nothing to match or repeat

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Item | None:
        if key[0] == "sku":
            return ctx.extra["objects"].get(key[1])
        if key[0] == "legacy":
            return ctx.extra["by_legacy"].get(key[1])
        return None

    def check_row(self, ctx: Context, values: dict[str, str], existing: Item | None) -> None:
        sku = values.get("sku")
        if existing is not None and sku and existing.code != sku:
            owner = existing
        else:
            owner = ctx.extra["by_legacy"].get(values.get("legacy_code", ""))
            if existing is not None or not sku or owner is None:
                return
        raise CellError(
            "sku", "sku_mismatch", f"The old code belongs to {owner.code}, not this SKU.",
            f"এই পুরোনো কোড {owner.code}-এর, এই এসকেইউ-এর নয়।",
        )  # fmt: skip

    def cells(self, ctx: Context, obj: Item) -> dict[str, str]:
        return {
            "sku": obj.code, "legacy_code": text(obj.legacy_code), "name_en": obj.name_en, "name_bn": obj.name_bn,
            "description": obj.description, "category": ctx.code_of("category", obj.category_id),
            "item_type": ctx.code_of("item_type", obj.item_type_id), "brand": ctx.code_of("brand", obj.brand_id),
            "manufacturer": ctx.code_of("manufacturer", obj.manufacturer_id),
            "base_uom": ctx.code_of("uom", obj.base_uom_id), "purchase_uom": ctx.code_of("uom", obj.purchase_uom_id),
            "issue_uom": ctx.code_of("uom", obj.issue_uom_id), "tracking_mode": obj.tracking_mode,
            "is_returnable": yn(obj.is_returnable), "shelf_life_days": text(obj.shelf_life_days),
            "standard_cost": number(obj.standard_cost), "hs_code": obj.hs_code,
        }  # fmt: skip

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Item:
        keys = [k for k, v in values.items() if v != "" or k.startswith(CF_PREFIX)]
        data = self.to_data(ctx, values, [k for k in keys if k != "sku"])
        data = {k: v for k, v in data.items() if v is not None or k == "custom_fields"}
        if values.get("sku"):
            data["sku"] = values["sku"]
        item = services.create_item(actor, ctx.organization, data)
        if values.get("is_active") == "no":
            services.set_item_active(actor, item, False)
        return item

    def after_create(self, ctx: Context, obj: Item, values: dict[str, str]) -> None:
        super().after_create(ctx, obj, values)
        if obj.legacy_code:
            ctx.extra["by_legacy"][obj.legacy_code] = obj
        ctx.extra.setdefault("custom", {})[obj.pk] = {}

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        ctx = Context(organization)
        load_units(ctx)
        load_categories(ctx)
        return {
            "tracking": list(TRACKING),
            "uom": sorted(ctx.forward["uom"]),
            "category": sorted(ctx.forward["category"]),
            "item_type": sorted(t.code for t in selectors.item_types(organization)),
            "brand": sorted(b.code for b in selectors.brands(organization)),
            "manufacturer": sorted(m.code for m in selectors.manufacturers(organization)),
        }


# ---------------------------------------------------------------- parties
class PartyEntity(Entity):
    key = ImportEntity.PARTY
    label_en, label_bn = "Receivers and customers", "গ্রহীতা ও গ্রাহক"
    import_permissions = (services.MANAGE_PARTY,)
    immutable = ("party_type",)
    keep_blank = ("is_active",)

    def columns(self, organization: Organization) -> list[Column]:
        return [
            Column("party_type", "Type", "ধরন", "enum", required=True, choices=PARTY_TYPES, example="CUSTOMER", list_name="party_type"),
            NAME_EN, NAME_BN,
            Column("phone", "Phone", "ফোন"), Column("email", "E-mail", "ই-মেইল"),
            Column("address", "Address", "ঠিকানা"), Column("notes", "Notes", "মন্তব্য"),
            IS_ACTIVE,
        ]  # fmt: skip

    def begin(self, organization: Organization) -> Context:
        ctx = Context(organization)
        unlinked = selectors.parties(organization).filter(
            user__isnull=True, employee__isnull=True, org_unit__isnull=True
        )
        ctx.extra["parties"] = {(p.party_type, p.name_en.lower()): p for p in unlinked}
        return ctx

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        return (values["party_type"], values["name_en"].lower())

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        return ctx.extra["parties"].get(key)

    def export_row(self, ctx: Context, obj: Party) -> dict[str, str]:
        return {
            "party_type": obj.party_type, "name_en": obj.name_en, "name_bn": obj.name_bn, "phone": obj.phone,
            "email": obj.email, "address": obj.address, "notes": obj.notes, "is_active": yn(obj.is_active),
        }  # fmt: skip

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Party:
        data = {k: v for k, v in values.items() if k != "is_active" and v != ""}
        party = services.create_party(actor, ctx.organization, data)
        if values.get("is_active") == "no":
            services.set_party_active(actor, party, False)
        return party

    def change(self, ctx: Context, actor: User, obj: Party, values: dict[str, str], changed: tuple[str, ...]) -> Party:
        data = {k: values[k] for k in changed if k != "is_active"}
        if data:
            obj = services.update_party(actor, obj, data)
        if "is_active" in changed:
            obj = services.set_party_active(actor, obj, values["is_active"] == "yes")
        return obj

    def after_create(self, ctx: Context, obj: Party, values: dict[str, str]) -> None:
        ctx.extra["parties"][(obj.party_type, obj.name_en.lower())] = obj

    def export_objects(self, organization: Organization, ctx: Context) -> Iterator[Party]:
        yield from sorted(ctx.extra["parties"].values(), key=lambda p: (p.party_type, p.name_en.lower()))

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        return {"party_type": list(PARTY_TYPES)}


ENTITIES: dict[str, Entity] = {
    e.key: e
    for e in (
        UomEntity(), ConversionEntity(), CategoryEntity(), ItemTypeEntity(), BrandEntity(), ManufacturerEntity(),
        ItemEntity(), SupplierEntity(), PartyEntity(),
    )
}  # fmt: skip
