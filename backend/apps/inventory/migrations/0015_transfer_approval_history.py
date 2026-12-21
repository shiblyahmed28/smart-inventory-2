"""Transfers approved before the approval engine (9.1) get their approval on record, so their history reads the same
as that of later ones. The transfers themselves are not touched."""

from django.db import migrations

TYPE = "transfer"


def record(apps, schema_editor):
    transfers = apps.get_model("inventory", "StockTransfer")
    instances = apps.get_model("workflow", "ApprovalInstance")
    actions = apps.get_model("workflow", "ApprovalAction")
    for row in transfers.objects.filter(approved_by__isnull=False).iterator():
        instance = instances.objects.create(
            organization_id=row.organization_id, document_type=TYPE, document_id=row.pk, document_number=row.number,
            document_version=row.version, warehouse_id=row.source_warehouse_id, requester_id=row.created_by_id,
            status="APPROVED", completed_at=row.approved_at,
        )  # fmt: skip
        actions.objects.create(
            organization_id=row.organization_id, instance=instance, step=0, actor_id=row.approved_by_id,
            action="APPROVE", comment="Approved before the approval engine",
        )  # fmt: skip


def forget(apps, schema_editor):
    instances = apps.get_model("workflow", "ApprovalInstance")
    instances.objects.filter(document_type=TYPE, workflow__isnull=True, steps=[]).delete()


class Migration(migrations.Migration):
    dependencies = [("inventory", "0014_line_identification"), ("workflow", "0001_initial")]
    operations = [migrations.RunPython(record, forget)]
