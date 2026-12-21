"""Permission codes of the settings registry (docs/modules/rbac.md catalogue)."""

from core.rbac.registry import PermissionDef, register

register(
    "settings_registry",
    PermissionDef("settings.config.view", "View settings", "সেটিংস দেখা", alias="SETTINGS_VIEW"),
    PermissionDef(
        "settings.config.manage", "Change settings", "সেটিংস পরিবর্তন", sensitive=True, alias="SETTINGS_MANAGE"
    ),
)
