from typing import Any

from django.apps import AppConfig


class WarehousesConfig(AppConfig):
    name = "apps.warehouses"
    label = "warehouses"
    verbose_name = "Warehouses"

    def ready(self) -> None:
        # The authorization engine (core) learns about warehouses only through this registered directory.
        from core.rbac.directory import register_warehouse_directory

        from .directory import DatabaseWarehouseDirectory

        directory: Any = DatabaseWarehouseDirectory()
        register_warehouse_directory(directory)
