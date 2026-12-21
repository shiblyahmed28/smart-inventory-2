from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "core.audit"
    label = "audit"
    default_auto_field = "django.db.models.UUIDField"

    def ready(self) -> None:
        from .adapters import keycloak_events  # noqa: F401  (registers the adapter implementations)
