"""Setting definitions of the inventory app (5.1). `inventory.capacity_check` is declared by the warehouses app."""

from core.settings_registry.registry import Level, SettingDef, SettingType, register

register(
    SettingDef(
        "inventory.allow_negative_stock",
        SettingType.BOOL,
        False,
        "Allow a warehouse to go below zero stock (never for serialized items); each such posting is audited",
        "গুদামকে শূন্যের নিচে মজুত যেতে দেওয়া (সিরিয়ালযুক্ত পণ্যের ক্ষেত্রে কখনোই নয়); প্রতিটি পোস্টিং অডিট হয়",
        levels=frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE}),
    ),
)

register(
    SettingDef(
        "inventory.allow_additional_opening",
        SettingType.BOOL,
        False,
        "Allow opening stock to be posted again for an item that already has it in the warehouse",
        "যে পণ্যের গুদামে প্রারম্ভিক মজুত আছে, তার প্রারম্ভিক মজুত আবার পোস্ট করতে দেওয়া",
        levels=frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE}),
    ),
)

register(
    SettingDef(
        "inventory.adjustment_approval",
        SettingType.BOOL,
        False,
        "An adjustment is posted by another person than the one who wrote it",
        "যিনি সমন্বয় লিখেছেন তাঁর বদলে অন্য একজন সেটি পোস্ট করবেন",
        levels=frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE}),
    ),
)

register(
    SettingDef(
        "inventory.transfer_approval",
        SettingType.BOOL,
        False,
        "A transfer is approved before it can be dispatched; approving reserves the stock",
        "স্থানান্তর পাঠানোর আগে অনুমোদন লাগে; অনুমোদনে মজুত সংরক্ষিত হয়",
        levels=frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE}),
    ),
)

register(
    SettingDef(
        "valuation.average_scope",
        SettingType.CHOICE,
        "ORGANIZATION",
        "One average cost (or FIFO queue) per item for the whole organization, or one per warehouse",
        "প্রতিটি পণ্যের গড় দর (বা FIFO সারি) পুরো প্রতিষ্ঠানে একটি, না প্রতি গুদামে আলাদা",
        levels=frozenset({Level.ORGANIZATION}),  # no system default to change under organizations that have stock
        choices=("ORGANIZATION", "WAREHOUSE"),
    ),
)

register(
    SettingDef(
        "inventory.oid_prefix",
        SettingType.TEXT,
        "INV",
        "Prefix of the OID given to new serialized units (INV-2026-000001)",
        "নতুন সিরিয়ালযুক্ত ইউনিটের OID-র প্রিফিক্স (INV-2026-000001)",
        levels=frozenset({Level.ORGANIZATION}),
        pattern=r"[A-Z0-9][A-Z0-9/_-]{0,19}",
    ),
)

register(
    SettingDef(
        "inventory.expiry_alert_days",
        SettingType.INT,
        30,
        "Warn this many days before a lot expires",
        "লটের মেয়াদ শেষের কত দিন আগে সতর্ক করা হবে",
        levels=frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE}),
        minimum=1,
        maximum=730,
    ),
)
