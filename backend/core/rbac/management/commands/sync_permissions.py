from typing import Any

from django.core.management.base import BaseCommand

from core.rbac import services


class Command(BaseCommand):
    help = "Copy the permission codes registered by every app (`<app>/permissions.py`) into the database."

    def handle(self, *args: Any, **options: Any) -> None:
        created, updated, deactivated = services.sync_permissions()
        self.stdout.write(f"permissions: {created} created, {updated} updated, {deactivated} deactivated")
