"""Permission codes of the warehouses app (4.1). `warehouses.warehouse.view` also reads the locations and the level
names of a warehouse and the team and policies of one. `warehouses.policy.manage` (4.2) changes item-warehouse
policies and the rules of item types."""

from core.rbac.registry import PermissionDef, register

register(
    "warehouses",
    PermissionDef(
        "warehouses.warehouse.view", "View warehouses and locations", "গুদাম ও অবস্থান দেখা", alias="WAREHOUSE_VIEW"
    ),
    PermissionDef("warehouses.warehouse.create", "Create warehouses", "গুদাম তৈরি", alias="WAREHOUSE_CREATE"),
    PermissionDef(
        "warehouses.warehouse.edit",
        "Edit, deactivate and reactivate warehouses",
        "গুদাম সম্পাদনা, নিষ্ক্রিয়করণ ও পুনরায় সক্রিয়করণ",
        alias="WAREHOUSE_EDIT",
    ),
    PermissionDef(
        "warehouses.location.manage",
        "Manage locations and their levels",
        "অবস্থান ও অবস্থানের স্তর ব্যবস্থাপনা",
    ),
    PermissionDef(
        "warehouses.policy.manage",
        "Manage item-warehouse policies and item type rules",
        "পণ্য-গুদাম নীতি ও পণ্যের ধরনের নিয়ম ব্যবস্থাপনা",
    ),
)
