"""The lot and unit columns of lines, movements and balances become foreign keys (5.4). Written by hand: the columns
keep their names and data, so they are renamed in Django's state and altered, not dropped and added."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0005_lots_units")]

    operations = [
        # the two constraints that name the columns are re-made, so Django's state uses the new field names
        migrations.RemoveConstraint(model_name="inventorybalance", name="inventory_balance_key_uniq"),
        migrations.RemoveConstraint(model_name="inventorybalance", name="inventory_balance_unit_not_negative"),
        migrations.RenameField(model_name="inventorymovement", old_name="lot_id", new_name="lot"),
        migrations.AlterField(
            model_name="inventorymovement",
            name="lot",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.inventorylot",
            ),
        ),
        migrations.RenameField(model_name="inventorymovement", old_name="unit_id", new_name="unit"),
        migrations.AlterField(
            model_name="inventorymovement",
            name="unit",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.inventoryunit",
            ),
        ),
        migrations.RenameField(model_name="inventorybalance", old_name="lot_id", new_name="lot"),
        migrations.AlterField(
            model_name="inventorybalance",
            name="lot",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.inventorylot",
            ),
        ),
        migrations.RenameField(model_name="inventorybalance", old_name="unit_id", new_name="unit"),
        migrations.AlterField(
            model_name="inventorybalance",
            name="unit",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.inventoryunit",
            ),
        ),
        migrations.RenameField(model_name="transactionline", old_name="lot_id", new_name="lot"),
        migrations.AlterField(
            model_name="transactionline",
            name="lot",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.inventorylot",
            ),
        ),
        migrations.RenameField(model_name="transactionline", old_name="unit_id", new_name="unit"),
        migrations.AlterField(
            model_name="transactionline",
            name="unit",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="inventory.inventoryunit",
            ),
        ),
        migrations.AddField(
            model_name="transactionline",
            name="cascaded",
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.AddConstraint(
            model_name="inventorybalance",
            constraint=models.UniqueConstraint(
                fields=("organization", "warehouse", "location", "item", "lot", "unit", "status"),
                name="inventory_balance_key_uniq",
                nulls_distinct=False,
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorybalance",
            constraint=models.CheckConstraint(
                condition=models.Q(("unit__isnull", True), ("allow_negative", False), _connector="OR"),
                name="inventory_balance_unit_not_negative",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorybalance",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("unit__isnull", True), models.Q(("on_hand__gte", 0), ("on_hand__lte", 1)), _connector="OR"
                ),
                name="inventory_balance_unit_is_one",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorybalance",
            constraint=models.UniqueConstraint(
                condition=models.Q(("on_hand__gt", 0), ("unit__isnull", False)),
                fields=("organization", "unit"),
                name="inventory_balance_unit_one_place",
            ),
        ),
    ]
