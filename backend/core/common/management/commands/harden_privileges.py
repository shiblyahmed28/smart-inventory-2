"""`manage.py harden_privileges --role <app role>`: take the privileges that could rewrite history away from the role
the application connects as (D-043 (5), D-055).

A trigger refuses UPDATE and DELETE on the append-only tables, but it cannot refuse `TRUNCATE` (Django's own test
flush needs it), so production removes the privilege instead: the application connects as a role that does not own the
tables and holds no TRUNCATE on them (and no UPDATE or DELETE on the pure append-only ones). Migrations run as the
owner role. Safe to run again after every migration. Needs the privilege to REVOKE (the table owner or a superuser).
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from psycopg import sql

# Tables whose rows are never rewritten, with the privileges the application role keeps.
APPEND_ONLY_TABLES = ("audit_auditlog", "inventory_inventorymovement", "inventory_costlayerconsumption")
# Documents: rows are changed in their DRAFT state and in one step of a POSTED one (a trigger decides), never truncated.
GUARDED_TABLES = ("inventory_inventorytransaction", "inventory_transactionline")


class Command(BaseCommand):
    help = "REVOKE TRUNCATE (and UPDATE / DELETE on append-only tables) on the ledger and audit tables from a role."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--role", required=True, help="The database role the application connects as.")

    def handle(self, *args: Any, **options: Any) -> None:
        role = options["role"]
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
            if cursor.fetchone() is None:
                raise CommandError(f"There is no database role {role!r}.")
            for table in (*APPEND_ONLY_TABLES, *GUARDED_TABLES):
                privileges = ["TRUNCATE"]
                if table in APPEND_ONLY_TABLES:
                    privileges += ["UPDATE", "DELETE"]
                statement = sql.SQL("REVOKE {privileges} ON TABLE {table} FROM {role}").format(
                    privileges=sql.SQL(", ").join(sql.SQL(p) for p in privileges),
                    table=sql.Identifier(table),
                    role=sql.Identifier(role),
                )
                cursor.execute(statement)
                self.stdout.write(f"{table}: revoked {', '.join(privileges)} from {role}")
