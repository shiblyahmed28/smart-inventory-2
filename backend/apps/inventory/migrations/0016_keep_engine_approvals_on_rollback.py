"""Rolling back 0015 must remove only what 0015 wrote. Its reverse also matches approvals the engine gave on the spot
(no chain, no steps), so they are marked first: this reverse runs before that one."""

from django.db import migrations

TYPE = "transfer"
WRITTEN_BY_0015 = "Approved before the approval engine"


def unmark(apps, schema_editor):
    """Migrating forward again: the marker is not a step, so it goes."""
    instances = apps.get_model("workflow", "ApprovalInstance")
    instances.objects.filter(document_type=TYPE, steps=[{"kept": True}]).update(steps=[])


def keep_the_engines(apps, schema_editor):
    instances = apps.get_model("workflow", "ApprovalInstance")
    actions = apps.get_model("workflow", "ApprovalAction")
    theirs = actions.objects.filter(comment=WRITTEN_BY_0015).values("instance_id")
    instances.objects.filter(document_type=TYPE, workflow__isnull=True, steps=[]).exclude(pk__in=theirs).update(
        steps=[{"kept": True}]
    )


class Migration(migrations.Migration):
    dependencies = [("inventory", "0015_transfer_approval_history")]
    operations = [migrations.RunPython(unmark, keep_the_engines)]
