"""Permission codes of labels (7.1). `identification.identifier.manage` is registered by the inventory app, which owns
the identifier table (D-058)."""

from core.rbac.registry import PermissionDef, register

register(
    "identification",
    PermissionDef("identification.label.print", "Print labels", "লেবেল প্রিন্ট করা"),
    PermissionDef("identification.template.manage", "Change label templates", "লেবেল টেমপ্লেট পরিবর্তন"),
    PermissionDef("identification.policy.manage", "Set identification policies", "শনাক্তকরণ নীতি ঠিক করা"),
)
