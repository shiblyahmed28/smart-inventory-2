"""Setting definitions of the files app."""

from core.settings_registry.registry import SettingDef, SettingType, register

from .sniff import DOCX, XLSX

TYPES = ("application/pdf", "image/png", "image/jpeg", "image/webp", DOCX, XLSX, "text/csv", "text/plain")

register(
    SettingDef(
        "files.max_upload_mb",
        SettingType.INT,
        10,
        "Largest attachment (MB)",
        "সর্বোচ্চ সংযুক্তির আকার (এমবি)",
        minimum=1,
        maximum=25,  # the proxy accepts requests up to 25 MB (deploy/nginx)
    ),
    SettingDef(
        "files.allowed_types",
        SettingType.MULTI_CHOICE,
        sorted(TYPES),
        "Allowed attachment types",
        "অনুমোদিত সংযুক্তির ধরন",
        choices=TYPES,
    ),
)
