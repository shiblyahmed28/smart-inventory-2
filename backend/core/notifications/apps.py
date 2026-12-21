from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class NotificationsConfig(AppConfig):
    name = "core.notifications"
    label = "notifications"
    default_auto_field = "django.db.models.UUIDField"

    def ready(self) -> None:
        from .adapters import email  # noqa: F401  (registers the e-mail adapters)
        from .handlers import connect

        autodiscover_modules("events")  # every app describes its notifying events in `<app>/events.py`
        connect()
