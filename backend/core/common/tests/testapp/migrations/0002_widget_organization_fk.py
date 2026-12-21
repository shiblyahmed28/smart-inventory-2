"""`OrgOwnedModel.organization` became a real foreign key in 1.1 (the test table is empty, so the column is simply
replaced)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("commontests", "0001_initial"),
        ("organizations", "0001_initial"),
    ]

    operations = [
        migrations.RemoveField(model_name="widget", name="organization_id"),
        migrations.AddField(
            model_name="widget",
            name="organization",
            field=models.ForeignKey(
                default=None,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="organizations.organization",
            ),
            preserve_default=False,
        ),
    ]
