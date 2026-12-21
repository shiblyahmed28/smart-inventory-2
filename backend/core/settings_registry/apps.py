from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class SettingsRegistryConfig(AppConfig):
    name = "core.settings_registry"
    label = "settings_registry"
    default_auto_field = "django.db.models.UUIDField"

    def ready(self) -> None:
        autodiscover_modules("settings_defs")  # every app registers its definitions in `<app>/settings_defs.py`
