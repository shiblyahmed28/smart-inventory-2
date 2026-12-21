"""CR-106: reset policy, per-warehouse counters and Bangla digits on number series. Every counter is kept: an existing
row becomes the fiscal-year counter of its year."""

import django.db.models.deletion
from django.db import migrations, models


def fill_period(apps, schema_editor):
    series = apps.get_model("settings_registry", "NumberSeries")
    for row in series.objects.select_related("fiscal_year").iterator():
        row.period = str(row.fiscal_year.code)
        row.save(update_fields=["period"])


class Migration(migrations.Migration):
    dependencies = [
        ("settings_registry", "0001_initial"),
        ("warehouses", "__first__"),
    ]

    operations = [
        migrations.AddField(
            model_name="numberseries",
            name="reset",
            field=models.CharField(
                choices=[("FISCAL_YEAR", "Every fiscal year"), ("MONTH", "Every month"), ("NEVER", "Never")],
                default="FISCAL_YEAR",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="numberseries",
            name="digits",
            field=models.CharField(choices=[("latin", "Latin"), ("bangla", "Bangla")], default="latin", max_length=6),
        ),
        migrations.AddField(
            model_name="numberseries",
            name="warehouse",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="warehouses.warehouse",
            ),
        ),
        migrations.AddField(
            model_name="numberseries",
            name="period",
            field=models.CharField(default="", max_length=10),
            preserve_default=False,
        ),
        migrations.RunPython(fill_period, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name="numberseries", name="uniq_number_series"),
        migrations.AddConstraint(
            model_name="numberseries",
            constraint=models.UniqueConstraint(
                fields=("organization", "doc_type", "period", "warehouse"),
                name="uniq_number_series_period",
                nulls_distinct=False,
            ),
        ),
    ]
