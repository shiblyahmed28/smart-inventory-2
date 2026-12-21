"""Settings of the approval engine (9.1). Each document type also has `workflow.<doc>.auto_approve_if_no_rule`,
declared where the type is registered."""

from core.settings_registry.registry import Level, SettingDef, SettingType, register

ORGANIZATION = frozenset({Level.SYSTEM, Level.ORGANIZATION})

register(
    SettingDef(
        "workflow.allow_self_approval",
        SettingType.BOOL,
        False,
        "People may approve what they wrote or asked for",
        "যিনি লিখেছেন বা চেয়েছেন তিনি নিজেই অনুমোদন করতে পারবেন",
        levels=ORGANIZATION,
    ),
)
register(
    SettingDef(
        "workflow.allow_delegation",
        SettingType.BOOL,
        False,
        "An approver may hand their approval to another person who may approve in that warehouse",
        "অনুমোদনকারী ঐ গুদামে অনুমোদনক্ষম অন্য কাউকে দায়িত্ব দিতে পারবেন",
        levels=ORGANIZATION,
    ),
)
register(
    SettingDef(
        "workflow.reresolve_approvers",
        SettingType.BOOL,
        False,
        "A waiting approval follows later changes of roles; otherwise its approvers stay as they were at the start",
        "অপেক্ষমাণ অনুমোদন পরবর্তী ভূমিকা পরিবর্তন অনুসরণ করবে; নইলে শুরুর অনুমোদনকারীরাই থাকবেন",
        levels=ORGANIZATION,
    ),
)
register(
    SettingDef(
        "workflow.reminder_hours",
        SettingType.INT,
        24,
        "Hours after which approvers are reminded of a waiting approval (0: never)",
        "কত ঘণ্টা পর অপেক্ষমাণ অনুমোদনের কথা মনে করিয়ে দেওয়া হবে (শূন্য: কখনো নয়)",
        levels=ORGANIZATION,
        minimum=0,
        maximum=720,
    ),
)

STORE = frozenset({Level.SYSTEM, Level.ORGANIZATION, Level.WAREHOUSE})

register(
    SettingDef(
        "workflow.reservation_expiry_days",
        SettingType.INT,
        7,
        "Days an approved requisition holds its stock before it expires (0: never)",
        "অনুমোদিত রিকুইজিশন কত দিন মজুত ধরে রাখবে (০: সীমাহীন)",  # noqa: RUF001
        levels=STORE,
        minimum=0,
        maximum=365,
    ),
)
register(
    SettingDef(
        "workflow.reservation_shortage",
        SettingType.CHOICE,
        "WAIT",
        "When there is not enough stock at approval: hold what there is and WAIT for the rest, or approve PARTIAL",
        "অনুমোদনের সময় মজুত কম হলে: যা আছে ধরে বাকির অপেক্ষা (WAIT), অথবা আংশিক অনুমোদন (PARTIAL)",
        levels=STORE,
        choices=("WAIT", "PARTIAL"),
    ),
)
register(
    SettingDef(
        "workflow.collection_reminder_hours",
        SettingType.INT,
        24,
        "Hours before a collection time at which the requester is reminded (0: no reminder)",
        "সংগ্রহের কত ঘণ্টা আগে অনুরোধকারীকে মনে করিয়ে দেওয়া হবে (০: নয়)",  # noqa: RUF001
        levels=STORE,
        minimum=0,
        maximum=168,
    ),
)

register(
    SettingDef(
        "workflow.custody_default_days",
        SettingType.INT,
        30,
        "Days a returnable item may be kept when its item type names none (0: no due date)",
        "পণ্যের ধরনে উল্লেখ না থাকলে ফেরতযোগ্য পণ্য কত দিন রাখা যাবে (০: সীমাহীন)",  # noqa: RUF001
        levels=STORE,
        minimum=0,
        maximum=3650,
    ),
)
