from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class RbacConfig(AppConfig):
    name = "core.rbac"
    label = "rbac"
    default_auto_field = "django.db.models.UUIDField"

    def ready(self) -> None:
        from core.common import events

        from . import checks, handlers  # noqa: F401  (importing registers the system check)

        autodiscover_modules("permissions")  # every app registers its permission codes in `<app>/permissions.py`
        events.subscribe("organizations.org_unit.changed", handlers.on_org_unit_changed)
