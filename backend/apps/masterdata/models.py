"""Master data building blocks: units, conversions, categories, item types, brands, manufacturers (3.1).

Every row belongs to one organization, is soft-deleted (`is_active`) and keeps the code it was created with. Items and
custom fields come in 3.2; `FUTURE` comments mark where they attach.
"""

from __future__ import annotations

from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class _Master(BaseModel, OrgOwnedModel, SoftDeleteModel):
    code = models.CharField(max_length=40)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        abstract = True
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} {self.name_en}"


class UomClass(models.TextChoices):
    COUNT = "COUNT", "Count"
    WEIGHT = "WEIGHT", "Weight"
    LENGTH = "LENGTH", "Length"
    VOLUME = "VOLUME", "Volume"
    AREA = "AREA", "Area"
    TIME = "TIME", "Time"
    OTHER = "OTHER", "Other"


class DisplayFormat(models.TextChoices):
    DECIMAL = "decimal", "Decimal"
    FT_IN = "ft-in", "Feet and inches"


class UOM(_Master):
    symbol = models.CharField(max_length=20, blank=True, default="")
    uom_class = models.CharField(max_length=10, choices=UomClass.choices)
    decimals_allowed = models.BooleanField(default=False)  # the posting service refuses 1.5 PCS
    # how quantities are written and read; `ft-in` is only for a unit whose stored number is feet (CR-103)
    display_format = models.CharField(max_length=10, choices=DisplayFormat.choices, default=DisplayFormat.DECIMAL)

    class Meta(_Master.Meta):
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_uom_code_per_org")]


class UOMConversion(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """`1 from_uom = factor to_uom`. Generic (no item), or item-specific, which wins and is the only way to cross
    classes (e.g. 1 ROLL of this wire = 90 M)."""

    from_uom = models.ForeignKey(UOM, on_delete=models.PROTECT, related_name="+")
    to_uom = models.ForeignKey(UOM, on_delete=models.PROTECT, related_name="+")
    factor = models.DecimalField(max_digits=24, decimal_places=12)
    item = models.ForeignKey("Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["from_uom__code", "to_uom__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "from_uom", "to_uom", "item"],
                nulls_distinct=False,
                name="uniq_uom_conversion",
            ),
            models.CheckConstraint(condition=Q(factor__gt=0), name="uom_conversion_factor_positive"),
            models.CheckConstraint(condition=~Q(from_uom=F("to_uom")), name="uom_conversion_two_units"),
        ]

    def __str__(self) -> str:
        return f"1 {self.from_uom_id} = {self.factor} {self.to_uom_id}"


class Category(_Master):
    """A node of the category tree. `path` is the ids of the ancestors and the node, `/a/b/c/`, so a subtree is one
    `startswith` query and the depth is the number of ids."""

    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    path = models.CharField(max_length=600, editable=False, default="")
    sku_prefix = models.CharField(max_length=20, blank=True, default="")  # items below it get SKUs like ELE-LAP-00001

    class Meta(_Master.Meta):
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_category_code_per_org")]
        indexes = [models.Index(fields=["organization", "path"], name="category_org_path_idx")]

    @property
    def depth(self) -> int:
        return self.path.count("/") - 1


class Tracking(models.TextChoices):
    BULK = "BULK", "Bulk (quantity only)"
    LOT = "LOT", "Lot or batch"
    SERIALIZED = "SERIALIZED", "Serialized"


class ItemType(_Master):
    default_tracking_mode = models.CharField(max_length=12, choices=Tracking.choices, default=Tracking.BULK)
    default_uom = models.ForeignKey(UOM, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    default_category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_returnable_default = models.BooleanField(default=False)
    # days an issued item of this type may be kept (9.6); empty: the organization's setting
    custody_days = models.PositiveIntegerField(null=True, blank=True)
    sku_prefix = models.CharField(max_length=20, blank=True, default="")  # used when the category has none
    # Identification policies may name an item type; its custom fields are the definitions with `item_type` set (3.2).

    class Meta(_Master.Meta):
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_item_type_code_per_org")]


class Brand(_Master):
    country = models.CharField(max_length=80, blank=True, default="")

    class Meta(_Master.Meta):
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_brand_code_per_org")]


class Manufacturer(_Master):
    country = models.CharField(max_length=80, blank=True, default="")

    class Meta(_Master.Meta):
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_manufacturer_code_per_org")]


class Item(_Master):
    """A stock definition (SKU). `code` is the SKU: system-generated or typed, unique per organization, never changed.
    `tracking_mode` and `base_uom` are locked once `has_movements` (service check and a database trigger)."""

    description = models.TextField(blank=True, default="")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")
    item_type = models.ForeignKey(ItemType, on_delete=models.PROTECT, related_name="+")
    brand = models.ForeignKey(Brand, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    manufacturer = models.ForeignKey(Manufacturer, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    base_uom = models.ForeignKey(UOM, on_delete=models.PROTECT, related_name="+")
    purchase_uom = models.ForeignKey(UOM, on_delete=models.PROTECT, related_name="+")
    issue_uom = models.ForeignKey(UOM, on_delete=models.PROTECT, related_name="+")
    tracking_mode = models.CharField(max_length=12, choices=Tracking.choices, default=Tracking.BULK)
    is_returnable = models.BooleanField(default=False)
    shelf_life_days = models.PositiveIntegerField(null=True, blank=True)
    standard_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    legacy_code = models.CharField(max_length=60, null=True, blank=True)  # e.g. a BR PL number; unique when set
    hs_code = models.CharField(max_length=20, blank=True, default="")
    has_movements = models.BooleanField(default=False)  # set by the posting service, never by the API

    class Meta(_Master.Meta):
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_item_sku_per_org"),
            models.UniqueConstraint(
                fields=["organization", "legacy_code"],
                condition=Q(legacy_code__isnull=False),
                name="uniq_item_legacy_code_per_org",
            ),
            models.CheckConstraint(
                condition=Q(shelf_life_days__isnull=True) | Q(shelf_life_days__gt=0), name="item_shelf_life_positive"
            ),
            models.CheckConstraint(
                condition=Q(standard_cost__isnull=True) | Q(standard_cost__gte=0),
                name="item_standard_cost_not_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "category"], name="item_org_category_idx"),
            models.Index(fields=["organization", "item_type"], name="item_org_type_idx"),
            # Trigram indexes on UPPER(...) so that Django's `icontains` (UPPER(col) LIKE UPPER(%x%)) can use them.
            GinIndex(OpClass(Upper("name_en"), name="gin_trgm_ops"), name="item_name_en_trgm"),
            GinIndex(OpClass(Upper("name_bn"), name="gin_trgm_ops"), name="item_name_bn_trgm"),
            GinIndex(OpClass(Upper("code"), name="gin_trgm_ops"), name="item_sku_trgm"),
            GinIndex(OpClass(Upper("legacy_code"), name="gin_trgm_ops"), name="item_legacy_code_trgm"),
        ]


class SkuCounter(BaseModel, OrgOwnedModel):
    """The next number of one SKU prefix. Unlike document numbers it never restarts with the fiscal year."""

    prefix = models.CharField(max_length=20)
    next_value = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "prefix"], name="uniq_sku_counter_per_org")]


class CustomEntity(models.TextChoices):
    ITEM = "ITEM", "Item"
    ITEM_TYPE = "ITEM_TYPE", "Item type"
    SUPPLIER = "SUPPLIER", "Supplier"
    WAREHOUSE = "WAREHOUSE", "Warehouse"
    LOT = "LOT", "Lot"
    UNIT = "UNIT", "Organization unit"


class FieldType(models.TextChoices):
    TEXT = "TEXT", "Text"
    NUMBER = "NUMBER", "Number"
    DATE = "DATE", "Date"
    BOOL = "BOOL", "Yes / no"
    CHOICE = "CHOICE", "One of a list"
    MULTI = "MULTI", "Several of a list"
    REF = "REF", "Reference to a record"


class RefEntity(models.TextChoices):
    ITEM = "ITEM", "Item"
    CATEGORY = "CATEGORY", "Category"
    BRAND = "BRAND", "Brand"
    MANUFACTURER = "MANUFACTURER", "Manufacturer"


class CustomFieldDefinition(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """A client-defined attribute of one entity (instead of columns per client). For ITEM, `item_type` limits it to the
    items of that type. Values are `CustomFieldValue` rows."""

    entity = models.CharField(max_length=12, choices=CustomEntity.choices)
    item_type = models.ForeignKey(ItemType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=40)
    label_en = models.CharField(max_length=200)
    label_bn = models.CharField(max_length=200, blank=True, default="")
    data_type = models.CharField(max_length=8, choices=FieldType.choices)
    choices = models.JSONField(default=list, blank=True)  # CHOICE / MULTI: [{"value", "label_en", "label_bn"}]
    ref_entity = models.CharField(max_length=14, choices=RefEntity.choices, blank=True, default="")  # REF only
    is_required = models.BooleanField(default=False)
    is_unique = models.BooleanField(default=False)
    is_searchable = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["entity", "sort_order", "code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "entity", "code"], name="uniq_custom_field_code")
        ]

    def __str__(self) -> str:
        return f"{self.entity}.{self.code}"


class CustomFieldValue(BaseModel, OrgOwnedModel):
    """One value of one definition for one record (`entity_id`). `value` is the typed JSON (numbers as strings);
    `value_text` is its plain text, used for search and for the uniqueness check."""

    definition = models.ForeignKey(CustomFieldDefinition, on_delete=models.PROTECT, related_name="values")
    entity_id = models.UUIDField()
    value = models.JSONField()
    value_text = models.TextField(blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["definition", "entity_id"], name="uniq_custom_value_per_record")]
        indexes = [
            models.Index(fields=["organization", "entity_id"], name="custom_value_entity_idx"),
            GinIndex(OpClass(Upper("value_text"), name="gin_trgm_ops"), name="custom_value_text_trgm"),
        ]


# ---------------------------------------------------------------- suppliers and receiver parties (3.3)
class Supplier(_Master):
    """Who stock is bought from. No bank account numbers are kept here (payment is not this product's job).
    FUTURE(10.x): supplier evaluation scores; `rating` is only a manual 1-5 mark until then."""

    contact_person = models.CharField(max_length=200, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    mobile = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    tin = models.CharField("TIN", max_length=30, blank=True, default="")
    bin_no = models.CharField("BIN", max_length=30, blank=True, default="")
    rating = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="uniq_supplier_code_per_org"),
            models.CheckConstraint(
                condition=Q(rating__isnull=True) | Q(rating__gte=1, rating__lte=5), name="supplier_rating_1_to_5"
            ),
        ]
        indexes = [models.Index(fields=["organization", "is_active"], name="supplier_org_active_idx")]


class PartyType(models.TextChoices):
    USER = "USER", "User"
    EMPLOYEE = "EMPLOYEE", "Employee"
    DEPARTMENT = "DEPARTMENT", "Department"
    OFFICE = "OFFICE", "Office"
    EXTERNAL_PERSON = "EXTERNAL_PERSON", "External person"
    CONTRACTOR = "CONTRACTOR", "Contractor"
    ORGANIZATION = "ORGANIZATION", "Organization"
    CUSTOMER = "CUSTOMER", "Customer / site"
    OTHER = "OTHER", "Other"


class Party(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """Whoever receives stock or takes custody of it; not necessarily a system user (CONCEPT §47).

    A party of type USER, EMPLOYEE, DEPARTMENT or OFFICE can be linked to the record it stands for. A linked party keeps
    no name or contact of its own: it shows the linked record's current ones (`display_*`). A party that is not linked
    has its own names. Linked parties are made on first use by `services.party_for()`."""

    party_type = models.CharField(max_length=20, choices=PartyType.choices)
    user = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey("accounts.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    name_en = models.CharField(max_length=200, blank=True, default="")
    name_bn = models.CharField(max_length=200, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["party_type", "name_en", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"], condition=Q(user__isnull=False), name="uniq_party_user_per_org"
            ),
            models.UniqueConstraint(
                fields=["organization", "employee"],
                condition=Q(employee__isnull=False),
                name="uniq_party_employee_per_org",
            ),
            models.UniqueConstraint(
                fields=["organization", "org_unit"],
                condition=Q(org_unit__isnull=False),
                name="uniq_party_org_unit_per_org",
            ),
            # The link columns must fit the type: USER has a user, EMPLOYEE an employee, DEPARTMENT / OFFICE may have
            # an organization unit, and the others have no link at all.
            models.CheckConstraint(
                condition=(
                    Q(party_type="USER", user__isnull=False, employee__isnull=True, org_unit__isnull=True)
                    | Q(party_type="EMPLOYEE", user__isnull=True, employee__isnull=False, org_unit__isnull=True)
                    | Q(party_type__in=["DEPARTMENT", "OFFICE"], user__isnull=True, employee__isnull=True)
                    | Q(
                        party_type__in=["EXTERNAL_PERSON", "CONTRACTOR", "ORGANIZATION", "CUSTOMER", "OTHER"],
                        user__isnull=True,
                        employee__isnull=True,
                        org_unit__isnull=True,
                    )
                ),
                name="party_link_fits_type",
            ),
            # A party that is not linked has to have a name.
            models.CheckConstraint(
                condition=~Q(name_en="")
                | Q(user__isnull=False)
                | Q(employee__isnull=False)
                | Q(org_unit__isnull=False),
                name="party_unlinked_has_name",
            ),
        ]
        indexes = [models.Index(fields=["organization", "party_type"], name="party_org_type_idx")]

    @property
    def is_linked(self) -> bool:
        return bool(self.user_id or self.employee_id or self.org_unit_id)

    @property
    def display_name_en(self) -> str:
        if self.employee_id:
            return str(self.employee.name_en)  # type: ignore[union-attr]
        if self.org_unit_id:
            return str(self.org_unit.name_en)  # type: ignore[union-attr]
        if self.user_id:
            return str(self.user.display_name or self.user.username)  # type: ignore[union-attr]
        return self.name_en

    @property
    def display_name_bn(self) -> str:
        if self.employee_id:
            return str(self.employee.name_bn)  # type: ignore[union-attr]
        if self.org_unit_id:
            return str(self.org_unit.name_bn)  # type: ignore[union-attr]
        if self.user_id:
            return ""
        return self.name_bn

    @property
    def display_phone(self) -> str:
        return str(self.employee.phone) if self.employee_id else ("" if self.is_linked else self.phone)  # type: ignore[union-attr]

    @property
    def display_email(self) -> str:
        if self.employee_id:
            return str(self.employee.email)  # type: ignore[union-attr]
        if self.user_id:
            return str(self.user.email)  # type: ignore[union-attr]
        return "" if self.is_linked else self.email

    def __str__(self) -> str:
        return f"{self.party_type} {self.display_name_en}"
