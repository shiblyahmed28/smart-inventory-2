"""`python manage.py seed_demo [--profile demo|test|large] [--reset] [--only NAME]` (see core/common/seeding.py)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from core.common.seeding import PROFILES, SeedContext, seeders


class Command(BaseCommand):
    help = (
        "Load demo data (idempotent: a second run creates no duplicates). --reset first removes what seeders created."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--profile", choices=PROFILES, help="default demo; naming `demo` also builds the demonstration history"
        )
        parser.add_argument(
            "--reset", action="store_true", help="remove seeded data first (development only: needs DEBUG)"
        )
        parser.add_argument("--only", help="run a single seeder by name")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["reset"] and not settings.DEBUG:
            raise CommandError(
                "--reset is refused unless DEBUG is true: it deletes data and must never run on a real server."
            )
        chosen = seeders(options["only"], story=options["profile"] == "demo")
        if not chosen:
            raise CommandError(f"No seeder named {options['only']!r}." if options["only"] else "No seeders registered.")
        ctx = SeedContext(profile=options["profile"] or "demo")
        if options["reset"]:
            for item in reversed(chosen):
                if item.reset:
                    self.stdout.write(f"reset {item.name}: removed {item.reset(ctx)}")
        for item in chosen:
            result = item.run(ctx)
            line = f"seed {item.name} [{ctx.profile}]: created {result.created}, already there {result.existing}"
            self.stdout.write(self.style.SUCCESS(line))
