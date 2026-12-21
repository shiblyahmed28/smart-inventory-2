"""Locations made before 5.4 get their internal barcode (the value `services/identifiers.location_value` gives)."""

from django.db import migrations

FORWARD = """
INSERT INTO inventory_inventoryidentifier
    (organization_id, target_type, target_id, technology, value, symbology, is_primary, is_internal, is_active)
SELECT organization_id, 'LOCATION', id, 'BARCODE', 'LOC-' || upper(right(replace(id::text, '-', ''), 12)),
       'CODE128', TRUE, TRUE, TRUE
FROM warehouses_location
ON CONFLICT DO NOTHING
"""
REVERSE = "DELETE FROM inventory_inventoryidentifier WHERE target_type = 'LOCATION' AND is_internal"


class Migration(migrations.Migration):
    dependencies = [("inventory", "0006_lot_unit_keys")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
