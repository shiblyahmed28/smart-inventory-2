"""All writes of the master data app (3.1), and `convert()`. Views stay thin; every write is audited in its own
transaction. Master data belongs to the whole organization, so changing it needs the permission organization-wide."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Count, Model, Q

from core.accounts.models import Employee, User
from core.audit import services as audit
from core.common.exceptions import ConflictError, PermissionDeniedError, UnprocessableError, ValidationFailed
from core.organizations.models import Organization, OrganizationMembership, OrgUnit, OrgUnitType
from core.rbac import selectors as rbac_selectors
from core.settings_registry import selectors as settings_selectors

from . import selectors
from .models import (
    UOM,
    Brand,
    Category,
    CustomEntity,
    CustomFieldDefinition,
    CustomFieldValue,
    DisplayFormat,
    FieldType,
    Item,
    ItemType,
    Manufacturer,
    Party,
    PartyType,
    RefEntity,
    SkuCounter,
    Supplier,
    UomClass,
    UOMConversion,
)

MANAGE_UOM = "masterdata.uom.manage"
MANAGE_CATEGORY = "masterdata.category.manage"
ITEM_CREATE = "masterdata.item.create"
ITEM_EDIT = "masterdata.item.edit"
MANAGE_FIELD = "masterdata.customfield.manage"
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,39}$")
QUANTUM = Decimal("0.000001")

UOM_FIELDS = ("code", "name_en", "name_bn", "symbol", "uom_class", "decimals_allowed", "display_format", "is_active")
CATEGORY_FIELDS = ("code", "name_en", "name_bn", "parent_id", "sku_prefix", "is_active")
TYPE_FIELDS = (
    "code", "name_en", "name_bn", "default_tracking_mode", "default_uom_id", "default_category_id",
    "is_returnable_default", "custody_days", "sku_prefix", "is_active",
)  # fmt: skip
PARTNER_FIELDS = ("code", "name_en", "name_bn", "country", "is_active")  # brands and manufacturers
CONVERSION_FIELDS = ("from_uom_id", "to_uom_id", "factor", "item_id", "is_active")


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _guard(actor: User, organization: Organization, permission: str) -> None:
    """Master data is shared by the whole organization, so holding the permission for one unit is not enough."""
    if not rbac_selectors.effective_scope(actor, organization, permission).everything:
        raise PermissionDeniedError(
            "Changing master data needs an organization-wide role.",
            message_bn="মাস্টার ডেটা পরিবর্তনের জন্য পুরো প্রতিষ্ঠানব্যাপী ভূমিকা প্রয়োজন।",
            code="scope_too_narrow",
        )


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v.strip() if isinstance(v, str) else v for k, v in data.items()}


def _check_code(code: str) -> str:
    code = code.strip().upper()
    if not CODE_RE.match(code):
        raise _invalid(
            "code",
            "The code uses capital letters, digits, '.', '_' and '-' (up to 40 characters).",
            "কোডে বড় হাতের অক্ষর, সংখ্যা, '.', '_' ও '-' (সর্বোচ্চ চল্লিশ অক্ষর) থাকতে পারে।",
        )
    return code


SKU_PREFIX_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,19}$")


def _check_prefix(prefix: str) -> str:
    prefix = prefix.strip().upper()
    if prefix and not SKU_PREFIX_RE.match(prefix):
        raise _invalid(
            "sku_prefix",
            "The SKU prefix uses capital letters, digits and '-' (up to 20 characters).",
            "SKU উপসর্গে বড় হাতের অক্ষর, সংখ্যা ও '-' (সর্বোচ্চ ২০ অক্ষর) থাকতে পারে।",
        )
    return prefix


def _check_name(name: str) -> None:
    if not name.strip():
        raise _invalid("name_en", "Enter the English name.", "ইংরেজি নামটি দিন।", "required")


def _save_new(row: Any) -> None:
    """Insert, turning the per-organization unique code into a clean 409."""
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        raise ConflictError(
            "This code is already used.", message_bn="এই কোডটি ইতিমধ্যে ব্যবহৃত হয়েছে।", code="duplicate_code"
        ) from None


def _reference(model: type[Model], organization: Organization, pk: uuid.UUID | None, field: str) -> Any:
    """A unit, category or similar named in the body: it must be this organization's own and active. Another
    organization's row is reported as not found, so nothing about it leaks."""
    if pk is None:
        return None
    row = model.objects.filter(pk=pk, organization=organization).first()  # type: ignore[attr-defined]
    if row is None:
        raise _invalid(field, "Not found.", "পাওয়া যায়নি।", "not_found")
    if not row.is_active:
        raise _invalid(
            field,
            "This record is deactivated and cannot be used for new ones.",
            "এই রেকর্ডটি নিষ্ক্রিয়; নতুন রেকর্ডে ব্যবহার করা যাবে না।",
            "inactive",
        )
    return row


def _set_active(actor: User, row: Any, active: bool, prefix: str, fields: tuple[str, ...]) -> None:
    before = audit.snapshot(row, fields)
    row.updated_by = actor
    if active:
        row.reactivate()
    else:
        row.deactivate(actor)
    audit.record(actor, f"{prefix}.{'reactivated' if active else 'deactivated'}", row,
                 audit.diff(before, audit.snapshot(row, fields)))  # fmt: skip


# ---------------------------------------------------------------- units of measure
def _check_format(uom: UOM) -> None:
    if uom.display_format == DisplayFormat.FT_IN and (uom.uom_class != UomClass.LENGTH or not uom.decimals_allowed):
        message = "Feet and inches needs a length unit that allows decimals."
        raise ValidationFailed(message, details=[{"field": "display_format", "code": "invalid", "message": message}])


@transaction.atomic
def create_uom(actor: User, organization: Organization, data: dict[str, Any]) -> UOM:
    _guard(actor, organization, MANAGE_UOM)
    data = _clean(data)
    _check_name(data.get("name_en", ""))
    uom = UOM(
        organization=organization, code=_check_code(data["code"]), name_en=data["name_en"],
        name_bn=data.get("name_bn", ""), symbol=data.get("symbol", ""), uom_class=data["uom_class"],
        decimals_allowed=data.get("decimals_allowed", False),
        display_format=data.get("display_format", "decimal"), created_by=actor, updated_by=actor,
    )  # fmt: skip
    _check_format(uom)
    _save_new(uom)
    audit.record(actor, "masterdata.uom.created", uom, audit.diff({}, audit.snapshot(uom, UOM_FIELDS)))
    return uom


@transaction.atomic
def update_uom(actor: User, uom: UOM, data: dict[str, Any]) -> UOM:
    _guard(actor, uom.organization, MANAGE_UOM)
    data = _clean(data)
    before = audit.snapshot(uom, UOM_FIELDS)
    for name in ("name_en", "name_bn", "symbol", "decimals_allowed", "display_format"):  # not code or class
        if name in data:
            setattr(uom, name, data[name])
    _check_name(uom.name_en)
    _check_format(uom)
    uom.updated_by = actor
    uom.save()
    audit.record(actor, "masterdata.uom.updated", uom, audit.diff(before, audit.snapshot(uom, UOM_FIELDS)))
    return uom


@transaction.atomic
def set_uom_active(actor: User, uom: UOM, active: bool) -> UOM:
    _guard(actor, uom.organization, MANAGE_UOM)
    _set_active(actor, uom, active, "masterdata.uom", UOM_FIELDS)
    return uom


# ---------------------------------------------------------------- conversions
def _round(value: Decimal) -> Decimal:
    return value.quantize(QUANTUM, rounding=ROUND_HALF_UP)


def _same_rule(organization: Organization, a: UOM, b: UOM, item: Item | None) -> Any:
    """An existing rule between the two units in either direction for the same item (or both generic)."""
    return UOMConversion.objects.filter(organization=organization, item=item).filter(
        Q(from_uom=a, to_uom=b) | Q(from_uom=b, to_uom=a)
    )


@transaction.atomic
def create_conversion(actor: User, organization: Organization, data: dict[str, Any]) -> UOMConversion:
    """`1 from = factor to`. A generic rule joins two units of one class; an item-specific one (`item`) may join
    any two and wins over the generic one for that item. A rule removed earlier is brought back with the new factor."""
    _guard(actor, organization, MANAGE_UOM)
    source = _reference(UOM, organization, data["from_uom"], "from_uom")
    target = _reference(UOM, organization, data["to_uom"], "to_uom")
    item = _reference(Item, organization, data.get("item"), "item")
    item_id = item.pk if item else None
    factor = Decimal(data["factor"])
    if source.pk == target.pk:
        raise _invalid("to_uom", "Choose two different units.", "দুটি ভিন্ন একক বেছে নিন।", "same_unit")
    if factor <= 0:
        raise _invalid("factor", "The factor must be greater than zero.", "গুণক শূন্যের বেশি হতে হবে।", "positive")
    if item_id is None and source.uom_class != target.uom_class:
        raise _invalid(
            "to_uom",
            "A rule for all items joins units of the same class. Use a rule for one item to cross classes.",
            "সব পণ্যের নিয়ম একই শ্রেণির এককের মধ্যে হয়। শ্রেণি পার হতে একটি পণ্যের নিয়ম ব্যবহার করুন।",
            "cross_class",
        )
    existing = _same_rule(organization, source, target, item).select_for_update().first()
    before: dict[str, Any] = {}
    if existing is not None and existing.is_active:
        raise ConflictError(
            "A conversion between these units already exists.",
            message_bn="এই দুটি এককের মধ্যে রূপান্তর আগেই আছে।",
            code="duplicate_conversion",
        )
    if existing is None:
        rule = UOMConversion(organization=organization, created_by=actor, item=item)
    else:  # removed earlier: the same pair, whichever way round it was written
        rule, before = existing, audit.snapshot(existing, CONVERSION_FIELDS)
        rule.is_active, rule.deactivated_at, rule.deactivated_by = True, None, None
    rule.from_uom, rule.to_uom, rule.factor, rule.updated_by = source, target, factor, actor
    _save_new(rule)
    audit.record(actor, "masterdata.uom_conversion.created", rule,
                 audit.diff(before, audit.snapshot(rule, CONVERSION_FIELDS)))  # fmt: skip
    return rule


@transaction.atomic
def update_conversion(actor: User, rule: UOMConversion, data: dict[str, Any]) -> UOMConversion:
    _guard(actor, rule.organization, MANAGE_UOM)
    before = audit.snapshot(rule, CONVERSION_FIELDS)
    factor = Decimal(data["factor"])
    if factor <= 0:
        raise _invalid("factor", "The factor must be greater than zero.", "গুণক শূন্যের বেশি হতে হবে।", "positive")
    rule.factor, rule.updated_by = factor, actor
    rule.save()
    audit.record(actor, "masterdata.uom_conversion.updated", rule,
                 audit.diff(before, audit.snapshot(rule, CONVERSION_FIELDS)))  # fmt: skip
    return rule


@transaction.atomic
def set_conversion_active(actor: User, rule: UOMConversion, active: bool) -> UOMConversion:
    _guard(actor, rule.organization, MANAGE_UOM)
    if active:
        _reference(UOM, rule.organization, rule.from_uom_id, "from_uom")
        _reference(UOM, rule.organization, rule.to_uom_id, "to_uom")
    _set_active(actor, rule, active, "masterdata.uom_conversion", CONVERSION_FIELDS)
    return rule


def convert(qty: Decimal | int | str, from_uom: UOM, to_uom: UOM, item: Any = None) -> Decimal:
    """`qty` of `from_uom` expressed in `to_uom`, rounded half up to 6 decimals.

    Looks for the rule of the item first, then the generic one; a rule works in both directions (dividing, not
    multiplying by a rounded inverse, so BOX(12) -> PCS -> BOX is exact). Units of different classes convert only
    through a rule of the item. There is no chaining of rules. Raises `ValidationFailed` (`no_conversion`) when
    nothing applies.
    """
    if isinstance(qty, float):
        raise TypeError("Quantities are Decimal, never float.")
    amount = Decimal(qty)
    if from_uom.organization_id != to_uom.organization_id:
        raise _invalid("to_uom", "Not found.", "পাওয়া যায়নি।", "not_found")
    if from_uom.pk == to_uom.pk:
        return _round(amount)
    item_id = getattr(item, "pk", item)
    for scope in ([item_id, None] if item_id is not None else [None]):
        rules = UOMConversion.objects.filter(organization_id=from_uom.organization_id, is_active=True)
        rules = (rules.filter(item_id=scope) if scope is not None else rules.filter(item__isnull=True)).filter(
            Q(from_uom=from_uom, to_uom=to_uom) | Q(from_uom=to_uom, to_uom=from_uom)
        )
        rule = rules.first()
        if rule is None or (scope is None and from_uom.uom_class != to_uom.uom_class):
            continue
        return _round(amount * rule.factor if rule.from_uom_id == from_uom.pk else amount / rule.factor)
    raise _invalid(
        "to_uom",
        f"There is no conversion from {from_uom.code} to {to_uom.code}.",
        f"{from_uom.code} থেকে {to_uom.code}-এ কোনো রূপান্তর নেই।",
        "no_conversion",
    )


# ---------------------------------------------------------------- categories
def max_depth(organization: Organization) -> int:
    return int(settings_selectors.get("masterdata.category_max_depth", org=organization))


def _check_depth(organization: Organization, deepest: int) -> None:
    limit = max_depth(organization)
    if deepest > limit:
        raise _invalid(
            "parent",
            f"The category tree can be {limit} levels deep.",
            f"ক্যাটাগরি ট্রি সর্বোচ্চ {limit} স্তরের হতে পারে।",
            "too_deep",
        )


@transaction.atomic
def create_category(actor: User, organization: Organization, data: dict[str, Any]) -> Category:
    _guard(actor, organization, MANAGE_CATEGORY)
    data = _clean(data)
    _check_name(data.get("name_en", ""))
    parent = _reference(Category, organization, data.get("parent"), "parent")
    _check_depth(organization, (parent.depth if parent else 0) + 1)
    category = Category(
        organization=organization, code=_check_code(data["code"]), name_en=data["name_en"],
        name_bn=data.get("name_bn", ""), parent=parent, sku_prefix=_check_prefix(data.get("sku_prefix", "")),
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _save_new(category)
    category.path = f"{parent.path if parent else '/'}{category.pk}/"
    Category.objects.filter(pk=category.pk).update(path=category.path)
    audit.record(actor, "masterdata.category.created", category,
                 audit.diff({}, audit.snapshot(category, CATEGORY_FIELDS)))  # fmt: skip
    return category


@transaction.atomic
def update_category(actor: User, category: Category, data: dict[str, Any]) -> Category:
    _guard(actor, category.organization, MANAGE_CATEGORY)
    data = _clean(data)
    before = audit.snapshot(category, CATEGORY_FIELDS)
    for name in ("name_en", "name_bn"):  # code stays as created; the parent changes only through `move`
        if name in data:
            setattr(category, name, data[name])
    if "sku_prefix" in data:
        category.sku_prefix = _check_prefix(data["sku_prefix"])
    _check_name(category.name_en)
    category.updated_by = actor
    category.save()
    audit.record(actor, "masterdata.category.updated", category,
                 audit.diff(before, audit.snapshot(category, CATEGORY_FIELDS)))  # fmt: skip
    return category


@transaction.atomic
def move_category(actor: User, category: Category, parent_id: uuid.UUID | None) -> Category:
    """Put a category (and everything under it) below another one, or at the top (`None`)."""
    _guard(actor, category.organization, MANAGE_CATEGORY)
    organization = category.organization
    category = Category.objects.select_for_update().get(pk=category.pk)
    parent = _reference(Category, organization, parent_id, "parent")
    if parent is not None and (parent.pk == category.pk or parent.path.startswith(category.path)):
        raise _invalid(
            "parent",
            "A category cannot be moved under itself or one of its own sub-categories.",
            "একটি ক্যাটাগরি নিজের বা নিজের উপ-ক্যাটাগরির অধীনে সরানো যায় না।",
            "cycle",
        )
    subtree = list(
        Category.objects.select_for_update().filter(organization=organization, path__startswith=category.path)
    )
    height = max(c.depth for c in subtree) - category.depth
    _check_depth(organization, (parent.depth if parent else 0) + 1 + height)
    before = audit.snapshot(category, CATEGORY_FIELDS) | {"path": category.path}
    old_path = category.path
    new_path = f"{parent.path if parent else '/'}{category.pk}/"
    for node in subtree:
        node.path = new_path + node.path[len(old_path) :]
        node.updated_by = actor
    category = next(node for node in subtree if node.pk == category.pk)
    category.parent = parent
    Category.objects.bulk_update(subtree, ["path", "updated_by"])
    category.save(update_fields=["parent"])
    audit.record(actor, "masterdata.category.moved", category,
                 audit.diff(before, audit.snapshot(category, CATEGORY_FIELDS) | {"path": category.path}))  # fmt: skip
    return category


@transaction.atomic
def set_category_active(actor: User, category: Category, active: bool) -> Category:
    _guard(actor, category.organization, MANAGE_CATEGORY)
    if not active and category.children.filter(is_active=True).exists():
        raise ConflictError(
            "Deactivate or move its sub-categories first.",
            message_bn="আগে এর উপ-ক্যাটাগরিগুলো নিষ্ক্রিয় করুন বা সরান।",
            code="has_active_children",
        )
    if (
        active
        and category.parent_id is not None
        and not Category.objects.filter(pk=category.parent_id, is_active=True).exists()
    ):
        raise ConflictError(
            "Reactivate its parent category first.",
            message_bn="আগে এর মূল ক্যাটাগরি সক্রিয় করুন।",
            code="parent_inactive",
        )
    _set_active(actor, category, active, "masterdata.category", CATEGORY_FIELDS)
    return category


# ---------------------------------------------------------------- item types
def _type_references(organization: Organization, data: dict[str, Any], current: ItemType | None) -> dict[str, Any]:
    """The unit and category of a type, checked only when they are being set (a type keeps working after its category
    was deactivated; it just cannot be pointed at one)."""
    found: dict[str, Any] = {}
    for field, model in (("default_uom", UOM), ("default_category", Category)):
        if field not in data:
            continue
        unchanged = current is not None and data[field] == getattr(current, f"{field}_id")
        found[field] = getattr(current, field) if unchanged else _reference(model, organization, data[field], field)
    return found


@transaction.atomic
def create_item_type(actor: User, organization: Organization, data: dict[str, Any]) -> ItemType:
    _guard(actor, organization, MANAGE_CATEGORY)
    data = _clean(data)
    _check_name(data.get("name_en", ""))
    item_type = ItemType(
        organization=organization, code=_check_code(data["code"]), name_en=data["name_en"],
        name_bn=data.get("name_bn", ""), created_by=actor, updated_by=actor,
        default_tracking_mode=data.get("default_tracking_mode", "BULK"),
        is_returnable_default=data.get("is_returnable_default", False),
        custody_days=data.get("custody_days"),
        sku_prefix=_check_prefix(data.get("sku_prefix", "")),
        **_type_references(organization, data, None),
    )  # fmt: skip
    _save_new(item_type)
    audit.record(actor, "masterdata.item_type.created", item_type,
                 audit.diff({}, audit.snapshot(item_type, TYPE_FIELDS)))  # fmt: skip
    return item_type


@transaction.atomic
def update_item_type(actor: User, item_type: ItemType, data: dict[str, Any]) -> ItemType:
    _guard(actor, item_type.organization, MANAGE_CATEGORY)
    data = _clean(data)
    before = audit.snapshot(item_type, TYPE_FIELDS)
    for field, row in _type_references(item_type.organization, data, item_type).items():
        setattr(item_type, field, row)
    for name in ("name_en", "name_bn", "default_tracking_mode", "is_returnable_default", "custody_days"):
        if name in data:
            setattr(item_type, name, data[name])
    if "sku_prefix" in data:
        item_type.sku_prefix = _check_prefix(data["sku_prefix"])
    _check_name(item_type.name_en)
    item_type.updated_by = actor
    item_type.save()
    audit.record(actor, "masterdata.item_type.updated", item_type,
                 audit.diff(before, audit.snapshot(item_type, TYPE_FIELDS)))  # fmt: skip
    return item_type


@transaction.atomic
def set_item_type_active(actor: User, item_type: ItemType, active: bool) -> ItemType:
    _guard(actor, item_type.organization, MANAGE_CATEGORY)
    _set_active(actor, item_type, active, "masterdata.item_type", TYPE_FIELDS)
    return item_type


# ---------------------------------------------------------------- brands and manufacturers
def _create_partner(actor: User, organization: Organization, model: Any, data: dict[str, Any], prefix: str) -> Any:
    _guard(actor, organization, MANAGE_CATEGORY)
    data = _clean(data)
    _check_name(data.get("name_en", ""))
    row = model(
        organization=organization, code=_check_code(data["code"]), name_en=data["name_en"],
        name_bn=data.get("name_bn", ""), country=data.get("country", ""), created_by=actor, updated_by=actor,
    )  # fmt: skip
    _save_new(row)
    audit.record(actor, f"{prefix}.created", row, audit.diff({}, audit.snapshot(row, PARTNER_FIELDS)))
    return row


def _update_partner(actor: User, row: Any, data: dict[str, Any], prefix: str) -> Any:
    _guard(actor, row.organization, MANAGE_CATEGORY)
    data = _clean(data)
    before = audit.snapshot(row, PARTNER_FIELDS)
    for name in ("name_en", "name_bn", "country"):
        if name in data:
            setattr(row, name, data[name])
    _check_name(row.name_en)
    row.updated_by = actor
    row.save()
    audit.record(actor, f"{prefix}.updated", row, audit.diff(before, audit.snapshot(row, PARTNER_FIELDS)))
    return row


@transaction.atomic
def create_brand(actor: User, organization: Organization, data: dict[str, Any]) -> Brand:
    return _create_partner(actor, organization, Brand, data, "masterdata.brand")


@transaction.atomic
def update_brand(actor: User, brand: Brand, data: dict[str, Any]) -> Brand:
    return _update_partner(actor, brand, data, "masterdata.brand")


@transaction.atomic
def set_brand_active(actor: User, brand: Brand, active: bool) -> Brand:
    _guard(actor, brand.organization, MANAGE_CATEGORY)
    _set_active(actor, brand, active, "masterdata.brand", PARTNER_FIELDS)
    return brand


@transaction.atomic
def create_manufacturer(actor: User, organization: Organization, data: dict[str, Any]) -> Manufacturer:
    return _create_partner(actor, organization, Manufacturer, data, "masterdata.manufacturer")


@transaction.atomic
def update_manufacturer(actor: User, manufacturer: Manufacturer, data: dict[str, Any]) -> Manufacturer:
    return _update_partner(actor, manufacturer, data, "masterdata.manufacturer")


@transaction.atomic
def set_manufacturer_active(actor: User, manufacturer: Manufacturer, active: bool) -> Manufacturer:
    _guard(actor, manufacturer.organization, MANAGE_CATEGORY)
    _set_active(actor, manufacturer, active, "masterdata.manufacturer", PARTNER_FIELDS)
    return manufacturer


# ---------------------------------------------------------------- SKU
ITEM_FIELDS = (
    "code", "name_en", "name_bn", "description", "category_id", "item_type_id", "brand_id", "manufacturer_id",
    "base_uom_id", "purchase_uom_id", "issue_uom_id", "tracking_mode", "is_returnable", "shelf_life_days",
    "standard_cost", "legacy_code", "hs_code", "is_active",
)  # fmt: skip
DEFAULT_SKU_PREFIX = "ITM"


def sku_prefix_for(category: Category, item_type: ItemType) -> str:
    """The prefix of the nearest category (itself, then its parents) that has one, else the item type's, else ITM."""
    ids = [part for part in category.path.strip("/").split("/") if part]
    by_id = {str(row.pk): row for row in Category.objects.filter(pk__in=ids)}
    for pk in reversed(ids):
        if pk in by_id and by_id[pk].sku_prefix:
            return by_id[pk].sku_prefix
    return item_type.sku_prefix or DEFAULT_SKU_PREFIX


def next_sku(organization: Organization, prefix: str) -> str:
    """`PREFIX-00001`, `PREFIX-00002`, ... The counter row stays locked until the item's transaction ends, so a rolled
    back item gives its number back. A number already taken by a typed-in SKU is skipped."""
    SkuCounter.objects.get_or_create(organization=organization, prefix=prefix)
    counter = SkuCounter.objects.select_for_update().get(organization=organization, prefix=prefix)
    while True:
        sku = f"{prefix}-{counter.next_value:05d}"
        counter.next_value += 1
        if not Item.objects.filter(organization=organization, code=sku).exists():
            break
    counter.save(update_fields=["next_value"])
    return sku


# ---------------------------------------------------------------- custom field values
class _BadValue(Exception):
    def __init__(self, code: str, en: str, bn: str) -> None:
        super().__init__(en)
        self.code, self.en, self.bn = code, en, bn


REF_MODELS: dict[str, Any] = {
    RefEntity.ITEM: Item, RefEntity.CATEGORY: Category, RefEntity.BRAND: Brand, RefEntity.MANUFACTURER: Manufacturer,
}  # fmt: skip
# Entities whose records can carry values (warehouses: through `apply_custom_values`). FUTURE(13.2): UNIT, LOT.
VALUE_ENTITIES = (CustomEntity.ITEM, CustomEntity.SUPPLIER, CustomEntity.WAREHOUSE)


def _parse_value(definition: CustomFieldDefinition, raw: Any, organization: Organization) -> tuple[Any, str]:
    """Check one value against its definition. Returns the typed JSON value and the plain text kept for search."""
    kind = definition.data_type
    wrong = _BadValue("invalid_type", "This value has the wrong type.", "মানটির ধরন ভুল।")
    if kind == FieldType.TEXT:
        if not isinstance(raw, str):
            raise wrong
        text = raw.strip()
        if len(text) > 2000:
            raise _BadValue("too_long", "At most 2000 characters.", "সর্বোচ্চ ২০০০ অক্ষর।")
        return text, text
    if kind == FieldType.NUMBER:
        if isinstance(raw, bool) or not isinstance(raw, (int, str, float)):
            raise wrong
        try:
            number = Decimal(str(raw).strip())
        except InvalidOperation:
            raise _BadValue("invalid_number", "Enter a number.", "একটি সংখ্যা দিন।") from None
        if not number.is_finite():
            raise _BadValue("invalid_number", "Enter a number.", "একটি সংখ্যা দিন।")
        text = format(number.normalize(), "f")
        return text, text
    if kind == FieldType.DATE:
        try:
            parsed = date.fromisoformat(raw) if isinstance(raw, str) else None
        except ValueError:
            parsed = None
        if parsed is None:
            raise _BadValue("invalid_date", "Enter a date as YYYY-MM-DD.", "তারিখ YYYY-MM-DD আকারে দিন।")
        return parsed.isoformat(), parsed.isoformat()
    if kind == FieldType.BOOL:
        if not isinstance(raw, bool):
            raise wrong
        return raw, "true" if raw else "false"
    if kind in (FieldType.CHOICE, FieldType.MULTI):
        options = {option["value"]: option for option in definition.choices}
        picked = [raw] if kind == FieldType.CHOICE else raw
        if (kind == FieldType.CHOICE and not isinstance(raw, str)) or not isinstance(picked, list):
            raise wrong
        if any(not isinstance(one, str) or one not in options for one in picked) or len(set(picked)) != len(picked):
            raise _BadValue("not_a_choice", "Choose from the listed values.", "তালিকার মান থেকে বেছে নিন।")
        picked = [value for value in options if value in picked]  # in the order of the list
        text = " ".join(f"{v} {options[v].get('label_en', '')} {options[v].get('label_bn', '')}" for v in picked)
        return (picked[0] if kind == FieldType.CHOICE else picked), text.strip()
    if kind == FieldType.REF:
        try:
            pk = uuid.UUID(str(raw))
        except ValueError:
            raise wrong from None
        target = REF_MODELS[definition.ref_entity].objects.filter(pk=pk, organization=organization, is_active=True)
        found = target.first()
        if found is None:
            raise _BadValue("not_found", "Not found.", "পাওয়া যায়নি।")
        return str(pk), found.name_en
    raise wrong  # pragma: no cover


def applicable_definitions(
    organization: Organization, item_type_id: uuid.UUID | None, entity: str = CustomEntity.ITEM
) -> list[CustomFieldDefinition]:
    """The active fields of `entity`; for items also those limited to the item's type."""
    found = CustomFieldDefinition.objects.for_org(organization).filter(entity=entity, is_active=True)
    if entity == CustomEntity.ITEM:
        found = found.filter(Q(item_type__isnull=True) | Q(item_type_id=item_type_id))
    return list(found)


def _detail(code: str, kind: str, message: str) -> dict[str, object]:
    return {"field": f"custom_fields.{code}", "code": kind, "message": message}


def _apply_custom_values(
    organization: Organization, item: Any, supplied: dict[str, Any], entity: str = CustomEntity.ITEM
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Store the values given for a record (an item or a supplier; an empty value clears the field), then check that
    every required field has a value. All problems are reported together, each with its path `custom_fields.<code>`.
    Returns the values before and after, by code. Runs inside the record's transaction."""
    definitions = {d.code: d for d in applicable_definitions(organization, getattr(item, "item_type_id", None), entity)}
    stored = {
        row.definition_id: row
        for row in CustomFieldValue.objects.filter(entity_id=item.pk, definition__in=definitions.values())
    }
    before = {code: stored[d.pk].value for code, d in definitions.items() if d.pk in stored}
    after = dict(before)
    problems: list[dict[str, object]] = []
    for code, raw in supplied.items():
        definition = definitions.get(code)
        if definition is None:
            problems.append(_detail(code, "unknown_field", "This field does not exist for this record."))
            continue
        if raw is None or raw == "" or raw == []:
            row = stored.pop(definition.pk, None)
            if row is not None:
                row.delete()
            after.pop(code, None)
            continue
        try:
            value, text = _parse_value(definition, raw, organization)
        except _BadValue as bad:
            problems.append(_detail(code, bad.code, bad.en))
            continue
        if definition.is_unique:
            # The definition row is the lock: two requests with the same value cannot both pass the check.
            CustomFieldDefinition.objects.select_for_update().get(pk=definition.pk)
            clash = CustomFieldValue.objects.filter(definition=definition, value=value).exclude(entity_id=item.pk)
            if clash.exists():
                problems.append(_detail(code, "not_unique", "Another record already has this value."))
                continue
        row = stored.get(definition.pk)
        if row is None:
            row = CustomFieldValue(organization=organization, definition=definition, entity_id=item.pk)
            stored[definition.pk] = row
        row.value, row.value_text = value, text
        row.save()
        after[code] = value
    problems += [
        _detail(code, "required", "This field is required.")
        for code, definition in definitions.items()
        if definition.is_required and code not in after
    ]
    if problems:
        raise ValidationFailed(
            "Some custom fields are not valid.", message_bn="কিছু কাস্টম ফিল্ড সঠিক নয়।", details=problems
        )
    return before, after


def apply_custom_values(
    organization: Organization, record: Any, supplied: dict[str, Any], entity: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """What another app calls to store the custom field values of one of its records (a warehouse): the same checks
    as for items and suppliers, all problems reported together as `custom_fields.<code>`. Must run inside the
    record's own transaction. Returns the values before and after, by code. Only entities in `VALUE_ENTITIES`."""
    if entity not in VALUE_ENTITIES or entity == CustomEntity.ITEM:
        raise ValueError(f"custom field values are not stored for {entity} here")
    return _apply_custom_values(organization, record, supplied, entity)


# ---------------------------------------------------------------- items
def _item_references(organization: Organization, data: dict[str, Any], current: Item | None) -> dict[str, Any]:
    """Category, type, brand, manufacturer and units named in the body: own organization and active. An unchanged
    reference is not checked again (an item keeps working after its category was deactivated)."""
    models: tuple[tuple[str, Any], ...] = (
        ("category", Category), ("item_type", ItemType), ("brand", Brand), ("manufacturer", Manufacturer),
        ("base_uom", UOM), ("purchase_uom", UOM), ("issue_uom", UOM),
    )  # fmt: skip
    found: dict[str, Any] = {}
    for field, model in models:
        if field not in data:
            continue
        unchanged = current is not None and data[field] == getattr(current, f"{field}_id")
        found[field] = getattr(current, field) if unchanged else _reference(model, organization, data[field], field)
    return found


def _check_convertible(item: Item) -> None:
    """Purchase and issue units must convert to the base unit (a generic rule, or a rule of this item)."""
    for field in ("purchase_uom", "issue_uom"):
        unit = getattr(item, field)
        if unit.pk == item.base_uom_id:
            continue
        try:
            convert(1, unit, item.base_uom, item=item)
        except ValidationFailed:
            raise _invalid(
                field,
                f"There is no conversion from {unit.code} to the base unit {item.base_uom.code}. Add one first.",
                f"{unit.code} থেকে মূল একক {item.base_uom.code}-এ রূপান্তর নেই। আগে একটি যোগ করুন।",
                "no_conversion",
            ) from None


def _legacy_code(organization: Organization, raw: Any, current: Item | None) -> str | None:
    code = (raw or "").strip() or None
    others = Item.objects.filter(organization=organization, legacy_code=code)
    if current is not None:
        others = others.exclude(pk=current.pk)
    if code and others.exists():
        raise ConflictError(
            "Another item already has this legacy code.",
            message_bn="অন্য একটি পণ্যের এই পুরনো কোড আছে।",
            code="duplicate_legacy_code",
        )
    return code


def _resolve_sku(organization: Organization, data: dict[str, Any], category: Category, item_type: ItemType) -> str:
    if data.get("sku"):
        return _check_code(data["sku"])
    if settings_selectors.get("masterdata.sku_mode", org=organization) == "MANUAL":
        raise _invalid("sku", "Enter the SKU.", "SKU দিন।", "required")
    return next_sku(organization, sku_prefix_for(category, item_type))


def _changes_of(item: Item, custom: dict[str, Any]) -> dict[str, Any]:
    return {**audit.snapshot(item, ITEM_FIELDS), "custom_fields": custom}


@transaction.atomic
def create_item(actor: User, organization: Organization, data: dict[str, Any]) -> Item:
    _guard(actor, organization, ITEM_CREATE)
    supplied = data.get("custom_fields") or {}
    data = _clean({k: v for k, v in data.items() if k != "custom_fields"})
    _check_name(data.get("name_en", ""))
    refs = _item_references(organization, data, None)
    for field in ("category", "item_type"):
        if refs.get(field) is None:
            raise _invalid(field, "This field is required.", "এই ঘরটি আবশ্যক।", "required")
    item_type: ItemType = refs["item_type"]
    base = refs.get("base_uom") or _reference(UOM, organization, item_type.default_uom_id, "base_uom")
    if base is None:
        raise _invalid("base_uom", "Choose the base unit.", "মূল একক বেছে নিন।", "required")
    item = Item(
        organization=organization, code=_resolve_sku(organization, data, refs["category"], item_type),
        name_en=data["name_en"], name_bn=data.get("name_bn", ""), description=data.get("description", ""),
        category=refs["category"], item_type=item_type, brand=refs.get("brand"), manufacturer=refs.get("manufacturer"),
        base_uom=base, purchase_uom=refs.get("purchase_uom") or base, issue_uom=refs.get("issue_uom") or base,
        tracking_mode=data.get("tracking_mode") or item_type.default_tracking_mode,
        is_returnable=data.get("is_returnable", item_type.is_returnable_default),
        shelf_life_days=data.get("shelf_life_days"), standard_cost=data.get("standard_cost"),
        legacy_code=_legacy_code(organization, data.get("legacy_code"), None), hs_code=data.get("hs_code", ""),
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _save_new(item)
    _check_convertible(item)
    _, after = _apply_custom_values(organization, item, supplied)
    audit.record(actor, "masterdata.item.created", item, audit.diff({}, _changes_of(item, after)))
    return item


@transaction.atomic
def update_item(actor: User, item: Item, data: dict[str, Any]) -> Item:
    _guard(actor, item.organization, ITEM_EDIT)
    organization = item.organization
    item = Item.objects.select_for_update().get(pk=item.pk)
    supplied = data.get("custom_fields") or {}
    data = _clean({k: v for k, v in data.items() if k != "custom_fields"})
    locked = ("tracking_mode" in data and data["tracking_mode"] != item.tracking_mode) or (
        "base_uom" in data and data["base_uom"] != item.base_uom_id
    )
    if item.has_movements and locked:
        raise UnprocessableError(
            "The tracking mode and the base unit cannot change once the item has stock movements.",
            message_bn="স্টক মুভমেন্ট হয়ে গেলে ট্র্যাকিং মোড ও মূল একক বদলানো যায় না।",
            code="locked_after_movements",
        )
    refs = _item_references(organization, data, item)
    for field in ("category", "item_type", "base_uom", "purchase_uom", "issue_uom"):
        if field in data and refs[field] is None:
            raise _invalid(field, "This field is required.", "এই ঘরটি আবশ্যক।", "required")
    before_custom = {
        code: row.value
        for code, row in (
            (d.code, CustomFieldValue.objects.filter(definition=d, entity_id=item.pk).first())
            for d in applicable_definitions(organization, item.item_type_id)
        )
        if row is not None
    }
    before = _changes_of(item, before_custom)
    for field, row in refs.items():
        setattr(item, field, row)
    for name in (
        "name_en", "name_bn", "description", "tracking_mode", "is_returnable", "shelf_life_days", "standard_cost",
        "hs_code",
    ):  # fmt: skip
        if name in data:
            setattr(item, name, data[name])
    if "legacy_code" in data:
        item.legacy_code = _legacy_code(organization, data["legacy_code"], item)
    _check_name(item.name_en)
    item.updated_by = actor
    item.save()
    _check_convertible(item)
    _, after_custom = _apply_custom_values(organization, item, supplied)
    audit.record(actor, "masterdata.item.updated", item, audit.diff(before, _changes_of(item, after_custom)))
    return item


@transaction.atomic
def set_item_active(actor: User, item: Item, active: bool) -> Item:
    _guard(actor, item.organization, ITEM_EDIT)
    _set_active(actor, item, active, "masterdata.item", ITEM_FIELDS)
    return item


# ---------------------------------------------------------------- custom field definitions
FIELD_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
FIELD_SNAPSHOT = (
    "entity", "item_type_id", "code", "label_en", "label_bn", "data_type", "choices", "ref_entity", "is_required",
    "is_unique", "is_searchable", "sort_order", "is_active",
)  # fmt: skip


def _check_choices(data_type: str, choices: Any) -> list[dict[str, str]]:
    if data_type not in (FieldType.CHOICE, FieldType.MULTI):
        if choices:
            raise _invalid("choices", "Only a list field has choices.", "শুধু তালিকা-ধরনের ফিল্ডে পছন্দ থাকে।")
        return []
    if not isinstance(choices, list) or not choices:
        raise _invalid("choices", "Give at least one choice.", "অন্তত একটি পছন্দ দিন।", "required")
    cleaned, seen = [], set()
    for option in choices:
        value = str(option.get("value", "")).strip() if isinstance(option, dict) else ""
        label_en = str(option.get("label_en", "")).strip() if isinstance(option, dict) else ""
        if not value or not label_en or value in seen:
            raise _invalid(
                "choices",
                "Each choice needs a unique value and an English label.",
                "প্রতিটি পছন্দের একটি অনন্য মান ও ইংরেজি লেবেল লাগবে।",
            )
        seen.add(value)
        cleaned.append({"value": value, "label_en": label_en, "label_bn": str(option.get("label_bn", "")).strip()})
    return cleaned


@transaction.atomic
def create_custom_field(actor: User, organization: Organization, data: dict[str, Any]) -> CustomFieldDefinition:
    _guard(actor, organization, MANAGE_FIELD)
    data = _clean(data)
    code = data["code"].strip().lower()
    if not FIELD_CODE_RE.match(code):
        raise _invalid(
            "code",
            "The code starts with a letter and uses small letters, digits and '_' (up to 40 characters).",
            "কোড অক্ষর দিয়ে শুরু হবে; ছোট হাতের অক্ষর, সংখ্যা ও '_' (সর্বোচ্চ চল্লিশ অক্ষর) চলবে।",
        )
    if not data.get("label_en", "").strip():
        raise _invalid("label_en", "Enter the English label.", "ইংরেজি লেবেল দিন।", "required")
    item_type = _reference(ItemType, organization, data.get("item_type"), "item_type")
    if item_type is not None and data["entity"] != CustomEntity.ITEM:
        raise _invalid(
            "item_type", "Only an item field can belong to an item type.", "শুধু পণ্যের ফিল্ড পণ্যের ধরনের হতে পারে।"
        )
    ref_entity = data.get("ref_entity", "")
    if (data["data_type"] == FieldType.REF) != bool(ref_entity):
        raise _invalid(
            "ref_entity",
            "A reference field names what it points to; other fields do not.",
            "রেফারেন্স ফিল্ডে কীসের দিকে নির্দেশ করে তা দিতে হয়; অন্য ফিল্ডে নয়।",
        )
    if data.get("is_unique") and data["data_type"] in (FieldType.BOOL, FieldType.MULTI):
        raise _invalid("is_unique", "This kind of field cannot be unique.", "এই ধরনের ফিল্ড অনন্য হতে পারে না।")
    definition = CustomFieldDefinition(
        organization=organization, entity=data["entity"], item_type=item_type, code=code, label_en=data["label_en"],
        label_bn=data.get("label_bn", ""), data_type=data["data_type"],
        choices=_check_choices(data["data_type"], data.get("choices")), ref_entity=ref_entity,
        is_required=data.get("is_required", False), is_unique=data.get("is_unique", False),
        is_searchable=data.get("is_searchable", False), sort_order=data.get("sort_order", 0),
        created_by=actor, updated_by=actor,
    )  # fmt: skip
    _save_new(definition)
    audit.record(actor, "masterdata.custom_field.created", definition,
                 audit.diff({}, audit.snapshot(definition, FIELD_SNAPSHOT)))  # fmt: skip
    return definition


@transaction.atomic
def update_custom_field(actor: User, definition: CustomFieldDefinition, data: dict[str, Any]) -> CustomFieldDefinition:
    """Labels, order, flags and (for a list field) choices change; the entity, code, kind and target never do."""
    _guard(actor, definition.organization, MANAGE_FIELD)
    data = _clean(data)
    definition = CustomFieldDefinition.objects.select_for_update().get(pk=definition.pk)
    before = audit.snapshot(definition, FIELD_SNAPSHOT)
    for name in ("label_en", "label_bn", "is_required", "is_searchable", "sort_order"):
        if name in data:
            setattr(definition, name, data[name])
    if not definition.label_en.strip():
        raise _invalid("label_en", "Enter the English label.", "ইংরেজি লেবেল দিন।", "required")
    if data.get("is_unique") and not definition.is_unique:
        if definition.data_type in (FieldType.BOOL, FieldType.MULTI):
            raise _invalid("is_unique", "This kind of field cannot be unique.", "এই ধরনের ফিল্ড অনন্য হতে পারে না।")
        duplicated = (
            CustomFieldValue.objects.filter(definition=definition)
            .values("value")
            .annotate(n=Count("id"))
            .filter(n__gt=1)
        )
        if duplicated.exists():
            raise ConflictError(
                "Some records already share a value, so the field cannot be made unique.",
                message_bn="কিছু রেকর্ডে একই মান আছে, তাই ফিল্ডটি অনন্য করা যায় না।",
                code="duplicates_exist",
            )
    if "is_unique" in data:
        definition.is_unique = data["is_unique"]
    if "choices" in data:
        definition.choices = _check_choices(definition.data_type, data["choices"])
        kept = {option["value"] for option in definition.choices}
        in_use = {
            one
            for row in CustomFieldValue.objects.filter(definition=definition)
            for one in (row.value if isinstance(row.value, list) else [row.value])
        }
        if in_use - kept:
            raise ConflictError(
                "A choice that records use cannot be removed.",
                message_bn="যে পছন্দ রেকর্ডে ব্যবহৃত হচ্ছে তা সরানো যায় না।",
                code="choice_in_use",
            )
    definition.updated_by = actor
    definition.save()
    audit.record(actor, "masterdata.custom_field.updated", definition,
                 audit.diff(before, audit.snapshot(definition, FIELD_SNAPSHOT)))  # fmt: skip
    return definition


@transaction.atomic
def set_custom_field_active(actor: User, definition: CustomFieldDefinition, active: bool) -> CustomFieldDefinition:
    """A deactivated field is hidden and no longer required; its stored values are kept."""
    _guard(actor, definition.organization, MANAGE_FIELD)
    _set_active(actor, definition, active, "masterdata.custom_field", FIELD_SNAPSHOT)
    return definition


# ---------------------------------------------------------------- suppliers (3.3)
MANAGE_SUPPLIER = "masterdata.supplier.manage"
MANAGE_PARTY = "masterdata.party.manage"
SUPPLIER_FIELDS = (
    "code", "name_en", "name_bn", "contact_person", "phone", "mobile", "email", "address", "tin", "bin_no", "rating",
    "is_active",
)  # fmt: skip
SUPPLIER_TEXT = ("name_en", "name_bn", "contact_person", "phone", "mobile", "email", "address", "tin", "bin_no")


def _check_rating(rating: Any) -> None:
    if rating is not None and (isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5):
        raise _invalid("rating", "The rating is a whole number from 1 to 5.", "রেটিং ১ থেকে ৫ এর মধ্যে পূর্ণসংখ্যা।")


def _supplier_snapshot(supplier: Supplier, custom: dict[str, Any]) -> dict[str, Any]:
    return {**audit.snapshot(supplier, SUPPLIER_FIELDS), "custom_fields": custom}


@transaction.atomic
def create_supplier(actor: User, organization: Organization, data: dict[str, Any]) -> Supplier:
    _guard(actor, organization, MANAGE_SUPPLIER)
    supplied = data.get("custom_fields") or {}
    data = _clean({k: v for k, v in data.items() if k != "custom_fields"})
    _check_name(data.get("name_en", ""))
    _check_rating(data.get("rating"))
    supplier = Supplier(
        organization=organization, code=_check_code(data["code"]), rating=data.get("rating"),
        created_by=actor, updated_by=actor, **{name: data.get(name, "") for name in SUPPLIER_TEXT},
    )  # fmt: skip
    _save_new(supplier)
    _, after = _apply_custom_values(organization, supplier, supplied, CustomEntity.SUPPLIER)
    audit.record(actor, "masterdata.supplier.created", supplier, audit.diff({}, _supplier_snapshot(supplier, after)))
    return supplier


@transaction.atomic
def update_supplier(actor: User, supplier: Supplier, data: dict[str, Any]) -> Supplier:
    """Everything but the code. A deactivated supplier can still be edited (it is history), just not chosen."""
    _guard(actor, supplier.organization, MANAGE_SUPPLIER)
    organization = supplier.organization
    supplier = Supplier.objects.select_for_update().get(pk=supplier.pk)
    supplied = data.get("custom_fields") or {}
    data = _clean({k: v for k, v in data.items() if k != "custom_fields"})
    if "rating" in data:
        _check_rating(data["rating"])
    before_custom = selectors.custom_values_for([supplier], CustomEntity.SUPPLIER)[supplier.pk]
    before = _supplier_snapshot(supplier, before_custom)
    for name in (*SUPPLIER_TEXT, "rating"):
        if name in data:
            setattr(supplier, name, data[name])
    _check_name(supplier.name_en)
    supplier.updated_by = actor
    supplier.save()
    _, after_custom = _apply_custom_values(organization, supplier, supplied, CustomEntity.SUPPLIER)
    audit.record(actor, "masterdata.supplier.updated", supplier,
                 audit.diff(before, _supplier_snapshot(supplier, after_custom)))  # fmt: skip
    return supplier


@transaction.atomic
def set_supplier_active(actor: User, supplier: Supplier, active: bool) -> Supplier:
    _guard(actor, supplier.organization, MANAGE_SUPPLIER)
    supplier = Supplier.objects.select_for_update().get(pk=supplier.pk)  # not the caller's copy, which may be stale
    _set_active(actor, supplier, active, "masterdata.supplier", SUPPLIER_FIELDS)
    return supplier


def supplier_for_document(organization: Organization, supplier_id: uuid.UUID | None) -> Supplier | None:
    """What a new document (receipt, purchase order, ...) calls to check the supplier it names: own organization and
    active, else 400 `not_found` / `inactive`. `None` is allowed: a receipt may have no supplier (CONCEPT §24)."""
    return _reference(Supplier, organization, supplier_id, "supplier")


# ---------------------------------------------------------------- receiver parties (3.3)
LINKED_ONLY_TEXT = ("name_en", "name_bn", "phone", "email")  # a linked party shows the linked record's own values
PARTY_FIELDS = (
    "party_type", "user_id", "employee_id", "org_unit_id", "name_en", "name_bn", "phone", "email", "address", "notes",
    "is_active",
)  # fmt: skip
LINK_FIELDS = {PartyType.USER: "user", PartyType.EMPLOYEE: "employee", PartyType.DEPARTMENT: "org_unit",
               PartyType.OFFICE: "org_unit"}  # fmt: skip


def _linked_record(organization: Organization, party_type: str, data: dict[str, Any]) -> tuple[str | None, Any]:
    """The record a new party stands for, from the body: (link column, record). USER and EMPLOYEE must name theirs;
    DEPARTMENT and OFFICE may; the other types may not. The record must be this organization's own and active."""
    column = LINK_FIELDS.get(PartyType(party_type))
    for other in {"user", "employee", "org_unit"} - {column}:
        if data.get(other) is not None:
            raise _invalid(other, f"A {party_type.lower().replace('_', ' ')} party has no {other} link.",
                           "এই ধরনের পক্ষের এই লিঙ্ক নেই।", "link_not_allowed")  # fmt: skip
    if column is None:
        return None, None
    pk = data.get(column)
    if pk is None:
        if party_type in (PartyType.USER, PartyType.EMPLOYEE):
            raise _invalid(
                column, "Choose the record this party stands for.", "পক্ষটি কাকে বোঝায় তা বেছে নিন।", "required"
            )
        return None, None
    if column == "user":
        member = OrganizationMembership.objects.filter(user_id=pk, organization=organization, is_active=True)
        if not member.filter(user__is_active=True).exists():
            raise _invalid("user", "Not found.", "পাওয়া যায়নি।", "not_found")
        return column, User.objects.get(pk=pk)
    model: Any = Employee if column == "employee" else OrgUnit
    return column, _reference(model, organization, pk, column)


def _existing_party(organization: Organization, column: str, record: Any) -> Party | None:
    return Party.objects.filter(organization=organization, **{column: record}).first()


def _insert_party(actor: User | None, organization: Organization, party: Party) -> Party:
    try:
        with transaction.atomic():
            party.save()
    except IntegrityError:
        raise ConflictError(
            "There is already a party for this record.", message_bn="এই রেকর্ডের জন্য ইতিমধ্যে একটি পক্ষ আছে।",
            code="duplicate_party",
        ) from None  # fmt: skip
    audit.record(actor, "masterdata.party.created", party, audit.diff({}, audit.snapshot(party, PARTY_FIELDS)),
                 organization=organization)  # fmt: skip
    return party


@transaction.atomic
def create_party(actor: User, organization: Organization, data: dict[str, Any]) -> Party:
    _guard(actor, organization, MANAGE_PARTY)
    data = _clean(data)
    party_type = data["party_type"]
    column, record = _linked_record(organization, party_type, data)
    party = Party(organization=organization, party_type=party_type, created_by=actor, updated_by=actor,
                  address=data.get("address", ""), notes=data.get("notes", ""))  # fmt: skip
    if column is not None:
        if any(data.get(name) for name in LINKED_ONLY_TEXT):
            raise _invalid("name_en", "A linked party shows the name and contact of the record it stands for.",
                           "সংযুক্ত পক্ষ লিঙ্ক করা রেকর্ডের নাম ও যোগাযোগ দেখায়।", "linked_party")  # fmt: skip
        setattr(party, column, record)
        if _existing_party(organization, column, record) is not None:
            raise ConflictError(
                "There is already a party for this record.", message_bn="এই রেকর্ডের জন্য ইতিমধ্যে একটি পক্ষ আছে।",
                code="duplicate_party",
            )  # fmt: skip
    else:
        _check_name(data.get("name_en", ""))
        for name in LINKED_ONLY_TEXT:
            setattr(party, name, data.get(name, ""))
    return _insert_party(actor, organization, party)


@transaction.atomic
def update_party(actor: User, party: Party, data: dict[str, Any]) -> Party:
    """A party never changes type or link. Names and contact belong to the party only when it is not linked."""
    _guard(actor, party.organization, MANAGE_PARTY)
    data = _clean(data)
    party = Party.objects.select_for_update().get(pk=party.pk)
    if party.is_linked and any(name in data for name in LINKED_ONLY_TEXT):
        raise _invalid(
            "name_en",
            "A linked party shows the name and contact of the record it stands for; change them there.",
            "সংযুক্ত পক্ষের নাম ও যোগাযোগ লিঙ্ক করা রেকর্ডে বদলান।",
            "linked_party",
        )
    before = audit.snapshot(party, PARTY_FIELDS)
    for name in (*LINKED_ONLY_TEXT, "address", "notes"):
        if name in data:
            setattr(party, name, data[name])
    if not party.is_linked:
        _check_name(party.name_en)
    party.updated_by = actor
    party.save()
    audit.record(actor, "masterdata.party.updated", party, audit.diff(before, audit.snapshot(party, PARTY_FIELDS)))
    return party


@transaction.atomic
def set_party_active(actor: User, party: Party, active: bool) -> Party:
    _guard(actor, party.organization, MANAGE_PARTY)
    party = Party.objects.select_for_update().get(pk=party.pk)  # not the caller's copy, which may be stale
    _set_active(actor, party, active, "masterdata.party", PARTY_FIELDS)
    return party


def party_for(obj: Any, *, organization: Organization | None = None, actor: User | None = None) -> Party:
    """The party that stands for a user, an employee or an organization unit; made on first use. Stock documents call
    this to name a receiver without anyone setting parties up first. It needs no permission (the document's own check
    covers it) and works for deactivated records too, because history refers to them. `organization` is needed for a
    user (a user can be in several) and must then be one the user belongs to."""
    if isinstance(obj, User):
        if organization is None:
            raise ValueError("party_for(user) needs the organization")
        if not OrganizationMembership.objects.filter(user=obj, organization=organization).exists():
            raise _invalid("user", "Not found.", "পাওয়া যায়নি।", "not_found")
        column, party_type = "user", PartyType.USER
    elif isinstance(obj, (Employee, OrgUnit)):
        if organization is not None and organization.pk != obj.organization_id:
            raise _invalid("record", "Not found.", "পাওয়া যায়নি।", "not_found")
        organization = obj.organization
        if isinstance(obj, Employee):
            column, party_type = "employee", PartyType.EMPLOYEE
        else:
            column = "org_unit"
            party_type = PartyType.OFFICE if obj.type == OrgUnitType.OFFICE else PartyType.DEPARTMENT
    else:
        raise TypeError(f"No party stands for a {type(obj).__name__}")
    assert organization is not None
    with transaction.atomic():
        found = _existing_party(organization, column, obj)
        if found is not None:
            return found
        party = Party(organization=organization, party_type=party_type, created_by=actor, updated_by=actor)
        setattr(party, column, obj)
        try:
            return _insert_party(actor, organization, party)
        except ConflictError:  # somebody else made it a moment ago
            found = _existing_party(organization, column, obj)
            assert found is not None
            return found


def party_for_document(organization: Organization, party_id: uuid.UUID | None) -> Party | None:
    """What a new stock document calls to check the receiver or customer it names: own organization and active."""
    return _reference(Party, organization, party_id, "party")


# ---------------------------------------------------------------- posting (5.2)
def mark_has_movements(organization: Organization, item_ids: Iterable[uuid.UUID]) -> None:
    """The posting service calls this before it reads the items, inside its transaction: from the first movement on,
    an item's tracking mode and base unit are locked. Only items not yet marked are row-locked (in id order), so a
    change of the base unit in flight is either seen by the posting or refused. No permission: posting is the act."""
    unmarked = (
        Item.objects.select_for_update(no_key=True)
        .filter(organization=organization, pk__in=set(item_ids), has_movements=False)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    if ids := list(unmarked):
        Item.objects.filter(pk__in=ids).update(has_movements=True)
