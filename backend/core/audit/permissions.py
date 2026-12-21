"""Permission codes of the audit app (docs/modules/rbac.md catalogue)."""

from core.rbac.registry import PermissionDef, register

register(
    "audit",
    PermissionDef("audit.log.view", "View the audit log", "অডিট লগ দেখা", sensitive=True),
    PermissionDef("audit.login.view", "View login history", "লগইনের ইতিহাস দেখা", sensitive=True),
)
