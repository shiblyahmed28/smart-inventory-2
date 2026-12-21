from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0020_pool_move_kind")]

    operations = [
        migrations.AddField(
            model_name="inventorystatus",
            name="stock_state",
            field=models.CharField(
                blank=True,
                choices=[
                    ("UNRESTRICTED", "Unrestricted"),
                    ("QUALITY_INSPECTION", "Quality inspection"),
                    ("BLOCKED", "Blocked"),
                    ("RETURNS", "Returns"),
                    ("IN_TRANSFER", "In transfer"),
                ],
                default="",
                max_length=20,
            ),
        ),
    ]
