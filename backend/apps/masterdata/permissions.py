"""Permission codes of the master data app (3.1). `masterdata.item.view` is also the right to read units, categories,
types, brands and manufacturers: whoever may see items needs them for display. Items and custom fields are written
with the codes below (3.2); suppliers and parties too (3.3). Parties are read with `masterdata.item.view` (D-046)."""

from core.rbac.registry import PermissionDef, register

register(
    "masterdata",
    PermissionDef(
        "masterdata.item.view", "View items and their master data", "পণ্য ও এর মাস্টার ডেটা দেখা", alias="ITEM_VIEW"
    ),
    PermissionDef(
        "masterdata.uom.manage", "Manage units of measure and conversions", "পরিমাপের একক ও রূপান্তর ব্যবস্থাপনা"
    ),
    PermissionDef(
        "masterdata.category.manage",
        "Manage categories, item types, brands and manufacturers",
        "ক্যাটাগরি, পণ্যের ধরন, ব্র্যান্ড ও প্রস্তুতকারক ব্যবস্থাপনা",
    ),
    PermissionDef("masterdata.item.create", "Create items", "পণ্য তৈরি", alias="ITEM_CREATE"),
    PermissionDef(
        "masterdata.item.edit", "Edit and deactivate items", "পণ্য সম্পাদনা ও নিষ্ক্রিয়করণ", alias="ITEM_EDIT"
    ),
    PermissionDef("masterdata.customfield.manage", "Manage custom field definitions", "কাস্টম ফিল্ড ব্যবস্থাপনা"),
    PermissionDef("masterdata.supplier.view", "View suppliers", "সরবরাহকারী দেখা"),
    PermissionDef("masterdata.supplier.manage", "Manage suppliers", "সরবরাহকারী ব্যবস্থাপনা"),
    PermissionDef("masterdata.party.manage", "Manage receiver parties", "গ্রহীতা পক্ষ ব্যবস্থাপনা"),
)
