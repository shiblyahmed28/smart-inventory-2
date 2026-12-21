"""Setting definitions of the organizations app."""

from core.settings_registry.registry import SettingDef, SettingType, register

register(
    SettingDef(
        "org.date_format",
        SettingType.CHOICE,
        "DD/MM/YYYY",
        "Date format",
        "তারিখের বিন্যাস",
        choices=("DD/MM/YYYY", "DD-MM-YYYY", "DD MMM YYYY", "YYYY-MM-DD"),
    ),
    SettingDef(
        "org.bangla_digits",
        SettingType.BOOL,
        True,
        "Show Bangla digits in the Bangla interface",
        "বাংলা ইন্টারফেসে বাংলা সংখ্যা দেখান",
    ),
)
