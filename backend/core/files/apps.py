from django.apps import AppConfig


class FilesConfig(AppConfig):
    name = "core.files"
    label = "files"
    default_auto_field = "django.db.models.UUIDField"

    def ready(self) -> None:
        from . import owners
        from .adapters import storage  # noqa: F401  (registers the adapter implementations)

        owners.register_core_owners()
