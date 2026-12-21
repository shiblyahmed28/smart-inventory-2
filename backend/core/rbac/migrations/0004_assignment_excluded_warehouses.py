from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("rbac", "0003_warehouse_scope_and_policies")]

    operations = [
        migrations.AddField(
            model_name="roleassignmentwarehouse",
            name="excluded",
            field=models.BooleanField(default=False),
        ),
    ]
