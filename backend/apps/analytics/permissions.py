"""Permission codes of dashboards (8.1) and reports (8.3). Which reports a role runs and exports is set per role
(`ReportRoleAccess`); monthly snapshots (8.6)."""

from core.rbac.registry import PermissionDef, register

register(
    "analytics",
    PermissionDef("analytics.dashboard.view", "See the operational dashboard", "কার্যক্রমের ড্যাশবোর্ড দেখা"),
    PermissionDef(
        "analytics.dashboard.management_view", "See the management dashboard", "ব্যবস্থাপনার ড্যাশবোর্ড দেখা"
    ),
    PermissionDef("analytics.dashboard.manage", "Set the dashboard layout of a role", "ভূমিকার ড্যাশবোর্ড সাজানো"),
    PermissionDef("analytics.report.view", "Use reports", "প্রতিবেদন ব্যবহার"),
    PermissionDef("analytics.report.export", "Export reports to files", "প্রতিবেদন ফাইলে রপ্তানি"),
    PermissionDef(
        "analytics.report.manage", "Set which roles run and export reports", "প্রতিবেদনে ভূমিকার অধিকার ঠিক করা"
    ),
    PermissionDef("analytics.snapshot.view", "See monthly stock snapshots", "মাসিক মজুতের স্ন্যাপশট দেখা"),
)
