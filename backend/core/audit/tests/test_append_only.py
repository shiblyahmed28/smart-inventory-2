"""AuditLog can be inserted and never changed: the Postgres trigger (raw SQL) and the Python guards."""

import uuid

import pytest
from django.db import DatabaseError, connection, transaction

from core.audit.models import AppendOnlyError, AuditLog

pytestmark = pytest.mark.django_db


@pytest.fixture
def entry() -> AuditLog:
    return AuditLog.objects.create(actor_type="SYSTEM", action="test.created", object_type="t", object_id=uuid.uuid4())


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_auditlog SET action = 'rewritten' WHERE id = %s", "DELETE FROM audit_auditlog WHERE id = %s"],
    ids=["update", "delete"],
)
def test_raw_sql_update_and_delete_are_refused_by_the_trigger(entry, statement):
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(statement, [entry.pk])
    assert AuditLog.objects.get(pk=entry.pk).action == "test.created"


def test_saving_an_existing_row_is_refused(entry):
    entry.action = "rewritten"
    with pytest.raises(AppendOnlyError):
        entry.save()


def test_deleting_an_instance_is_refused(entry):
    with pytest.raises(AppendOnlyError):
        entry.delete()


def test_queryset_update_delete_and_bulk_update_are_refused(entry):
    rows = AuditLog.objects.filter(pk=entry.pk)
    with pytest.raises(AppendOnlyError):
        rows.update(action="rewritten")
    with pytest.raises(AppendOnlyError):
        rows.delete()
    with pytest.raises(AppendOnlyError):
        AuditLog.objects.bulk_update([entry], ["action"])
    assert rows.exists()
