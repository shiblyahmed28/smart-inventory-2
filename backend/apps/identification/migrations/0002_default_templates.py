"""Organizations that exist already get the three standard templates (new ones get them when they are created)."""

from django.db import migrations

ROWS = (
    ("SMALL", "Small 50 x 25 mm", "ছোট ৫০ x ২৫ মিমি", "SINGLE", "50", "25", 1, 1, "CODE128", ["name", "value"]),
    (
        "LARGE", "Large 100 x 50 mm", "বড় ১০০ x ৫০ মিমি", "SINGLE", "100", "50", 1, 1, "BOTH",
        ["name", "value", "sku", "category", "lot_no", "expiry_date", "serial_no", "location_path"],
    ),
    (
        "A4-3X8", "A4 sheet, 3 x 8", "A4 পাতা, ৩ x ৮", "SHEET", "70", "37.12", 3, 8, "CODE128",
        ["name", "value", "lot_no", "expiry_date"],
    ),
)  # fmt: skip


def add(apps, schema_editor):
    Organization = apps.get_model("organizations", "Organization")
    LabelTemplate = apps.get_model("identification", "LabelTemplate")
    for organization in Organization.objects.all().iterator():
        LabelTemplate.objects.bulk_create(
            [
                LabelTemplate(
                    organization=organization, code=code, name_en=en, name_bn=bn, layout=layout, width_mm=width,
                    height_mm=height, columns=columns, rows=rows, symbology=symbology, language="both", fields=fields,
                )
                for code, en, bn, layout, width, height, columns, rows, symbology, fields in ROWS
            ],
            ignore_conflicts=True,
        )  # fmt: skip


class Migration(migrations.Migration):
    dependencies = [("identification", "0001_labels")]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
