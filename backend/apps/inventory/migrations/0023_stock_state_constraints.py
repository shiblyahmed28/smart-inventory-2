from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("inventory", "0022_stock_state_backfill")]

    operations = [
        migrations.AddConstraint(
            model_name="inventorystatus",
            constraint=models.CheckConstraint(
                condition=Q(counts_as_stock=True, stock_state__gt="") | Q(counts_as_stock=False, stock_state=""),
                name="inventory_status_state_iff_stock",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorystatus",
            constraint=models.CheckConstraint(
                condition=Q(available_for_issue=False) | Q(stock_state="UNRESTRICTED"),
                name="inventory_status_issuable_unrestricted",
            ),
        ),
    ]
