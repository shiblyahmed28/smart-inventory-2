"""Permission codes of the files app (docs/modules/rbac.md catalogue)."""

from core.rbac.registry import PermissionDef, register

register(
    "files",
    PermissionDef("files.attachment.view", "View and download attachments", "সংযুক্তি দেখা ও ডাউনলোড"),
    PermissionDef("files.attachment.upload", "Attach files", "ফাইল সংযুক্ত করা"),
)
