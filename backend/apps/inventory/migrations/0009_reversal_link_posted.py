"""The reversal that a transaction is marked reversed by must itself be posted (phase 5 review): a draft one could be
cancelled afterwards, leaving the original REVERSED with its stock never put back."""

from importlib import import_module

from django.db import migrations

previous = import_module("apps.inventory.migrations.0008_reversal_link_guard")

POSTED = previous.LINK.replace("r.txn_type = 'REVERSAL'", "r.txn_type = 'REVERSAL' AND r.state = 'POSTED'")


class Migration(migrations.Migration):
    dependencies = [("inventory", "0008_reversal_link_guard")]
    operations = [
        migrations.RunSQL(
            previous.GUARD.replace("{link}", POSTED), reverse_sql=previous.GUARD.replace("{link}", previous.LINK)
        )
    ]
