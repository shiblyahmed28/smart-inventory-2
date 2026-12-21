"""Permission codes of the accounts app (docs/modules/rbac.md catalogue)."""

from core.rbac.registry import PermissionDef, register

register(
    "accounts",
    PermissionDef("users.user.view", "View users", "ব্যবহারকারী দেখা", alias="USER_VIEW"),
    PermissionDef("users.user.create", "Create users", "ব্যবহারকারী তৈরি", alias="USER_CREATE"),
    PermissionDef("users.user.edit", "Edit users", "ব্যবহারকারী সম্পাদনা", alias="USER_EDIT"),
    PermissionDef("users.user.deactivate", "Deactivate users", "ব্যবহারকারী নিষ্ক্রিয় করা", alias="USER_DEACTIVATE"),
    PermissionDef("users.user.reset_password", "Send a password reset e-mail", "পাসওয়ার্ড রিসেট ইমেইল পাঠানো"),
    PermissionDef("users.employee.view", "View employees", "কর্মী দেখা"),
    PermissionDef("users.employee.manage", "Manage employees", "কর্মী ব্যবস্থাপনা"),
    PermissionDef("users.session.force_logout", "Force a user to sign out", "ব্যবহারকারীকে জোর করে লগআউট"),
)
