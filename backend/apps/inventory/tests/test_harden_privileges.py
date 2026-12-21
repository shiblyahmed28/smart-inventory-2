"""N1 of the phase 2 review: TRUNCATE is refused by privilege, because a trigger would break Django's test flush."""

from __future__ import annotations

import uuid
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction

pytestmark = pytest.mark.django_db

TABLES = (
    "audit_auditlog",
    "inventory_inventorymovement",
    "inventory_inventorytransaction",
    "inventory_transactionline",
)


@pytest.fixture
def app_role():
    role = f"si_app_{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        cursor.execute(f'CREATE ROLE "{role}" NOLOGIN')
        for table in TABLES:
            cursor.execute(f'GRANT ALL ON TABLE "{table}" TO "{role}"')
    return role


def as_role(role: str, statement: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(f'SET LOCAL ROLE "{role}"')
        cursor.execute(statement)  # on an error the surrounding atomic() block rolls the role back with the rest
        cursor.execute("RESET ROLE")


def test_the_role_cannot_truncate_the_ledger_and_audit_tables(app_role):
    call_command("harden_privileges", role=app_role, stdout=StringIO())
    for table in TABLES:
        with pytest.raises(DatabaseError, match="permission denied"), transaction.atomic():
            as_role(app_role, f'TRUNCATE TABLE "{table}" CASCADE')


def test_the_append_only_tables_also_lose_update_and_delete(app_role):
    call_command("harden_privileges", role=app_role, stdout=StringIO())
    for statement in (
        "UPDATE inventory_inventorymovement SET qty_delta = 1",
        "DELETE FROM inventory_inventorymovement",
        "DELETE FROM audit_auditlog",
    ):
        with pytest.raises(DatabaseError, match="permission denied"), transaction.atomic():
            as_role(app_role, statement)


def test_the_role_keeps_what_the_application_needs(app_role, org):
    call_command("harden_privileges", role=app_role, stdout=StringIO())
    as_role(app_role, "SELECT count(*) FROM inventory_inventorymovement")  # reads
    as_role(app_role, "SELECT count(*) FROM inventory_inventorytransaction")
    as_role(app_role, "UPDATE inventory_inventorytransaction SET remarks = remarks WHERE false")  # trigger decides


def test_running_it_twice_is_harmless_and_an_unknown_role_is_an_error(app_role):
    call_command("harden_privileges", role=app_role, stdout=StringIO())
    call_command("harden_privileges", role=app_role, stdout=StringIO())
    with pytest.raises(CommandError, match="no database role"):
        call_command("harden_privileges", role="does_not_exist_" + uuid.uuid4().hex[:6])
