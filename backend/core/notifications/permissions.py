"""Permission codes of the notifications app (docs/modules/rbac.md catalogue)."""

from core.rbac.registry import PermissionDef, register

register(
    "notifications",
    PermissionDef(
        "notifications.rule.manage", "Manage notification rules", "বিজ্ঞপ্তির নিয়ম পরিচালনা", sensitive=True
    ),
    PermissionDef("settings.email.manage", "Manage e-mail settings", "ইমেইল সেটিংস পরিচালনা", sensitive=True),
)
