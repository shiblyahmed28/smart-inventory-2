"""Setting definitions of the warehouses app. `inventory.capacity_check` belongs to the inventory module by name (the
posting service reads it, 5.2) but the capacity it governs is a property of a location, so it is declared here."""

from core.settings_registry.registry import Level, SettingDef, SettingType, register

ORG_AND_WAREHOUSE = frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE})

register(
    SettingDef(
        "inventory.capacity_check",
        SettingType.CHOICE,
        "SOFT",
        "A location over its capacity: warn (SOFT) or refuse the posting (HARD)",
        "ধারণক্ষমতার বেশি হলে: সতর্ক করা (SOFT) নাকি পোস্টিং প্রত্যাখ্যান (HARD)",
        levels=ORG_AND_WAREHOUSE,
        choices=("SOFT", "HARD"),
    ),
    SettingDef(
        "warehouses.maintenance_receipts",
        SettingType.BOOL,
        False,
        "Allow stock to be received into a location under maintenance (issues are always allowed)",
        "রক্ষণাবেক্ষণাধীন অবস্থানে মজুত গ্রহণের অনুমতি (প্রদান সবসময় অনুমোদিত)",
        levels=ORG_AND_WAREHOUSE,
    ),
)
