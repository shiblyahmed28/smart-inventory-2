"""`manage.py migrate_check`: fail if models have no migration, then migrate a scratch database from zero."""

from typing import Any

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Verify there are no missing migrations and that all migrations apply to an empty database."

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            call_command("makemigrations", check=True, dry_run=True, verbosity=0)
        except SystemExit as exc:
            raise CommandError("Model changes without a migration. Run makemigrations.") from exc
        original = connection.settings_dict["NAME"]
        name = connection.creation.create_test_db(verbosity=0, autoclobber=True, keepdb=False)
        try:
            self.stdout.write(f"migrated scratch database {name} from zero: OK")
        finally:
            connection.creation.destroy_test_db(original, verbosity=0)
