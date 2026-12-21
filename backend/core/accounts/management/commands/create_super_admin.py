"""`python manage.py create_super_admin --email <e> --username <u>`: bootstrap the first Super Admin.

Creates the Keycloak user with a one-time temporary password (the user must change it at first sign-in) and the local
row with `is_super_admin`. The password is printed once to the terminal; it is never stored, logged or returned by an
API. Keycloak owns passwords (invariant 16).
"""

from __future__ import annotations

import secrets
import string
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from core.accounts import services
from core.common.exceptions import ApiError


def temporary_password() -> str:
    """16 characters with every class, so it meets a typical Keycloak password policy."""
    alphabet = string.ascii_letters + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(12))
    classes = (string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%")
    return body + "".join(secrets.choice(chars) for chars in classes)


class Command(BaseCommand):
    help = "Create the first Super Admin (Keycloak user with a one-time temporary password + local row)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--email", required=True, help="e-mail address of the person (given by the human)")
        parser.add_argument("--username", required=True)
        parser.add_argument("--name", default="", help="display name (default: the username)")

    def handle(self, *args: Any, **options: Any) -> None:
        password = temporary_password()
        try:
            user = services.create_super_admin(options["username"], options["email"], options["name"], password)
        except ApiError as exc:
            detail = f" ({exc.details[0]['field']})" if exc.details else ""
            raise CommandError(f"{exc.message}{detail}") from None
        self.stdout.write(f"Super admin '{user.username}' created ({user.email}).")
        self.stdout.write("One-time temporary password (shown once; Keycloak will force a change at first sign-in):")
        self.stdout.write(password)
