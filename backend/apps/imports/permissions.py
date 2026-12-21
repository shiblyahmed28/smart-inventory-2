"""Permission code of the imports app (3.5). One code opens the whole feature: templates, exports, uploads, previews,
commits and the job history. What a job may *change* is decided by the master data permissions of its entity, which
the upload checks first (an import never gives anyone more power than the screens do)."""

from core.rbac.registry import PermissionDef, register

register(
    "imports",
    PermissionDef(
        "imports.job.run",
        "Import and export master data with Excel files",
        "এক্সেল ফাইলে মাস্টার ডেটা ইম্পোর্ট ও এক্সপোর্ট",
        sensitive=True,
    ),
)
