"""CR-102: put every existing status in a state and give every organization the quality inspection status.

An organization's own status goes by its flags: issuable is unrestricted, other stock is blocked. A status of theirs
already coded QUALITY_INSPECTION is kept, and counts as quality inspection unless it is issuable or not stock.
"""

from django.db import migrations

FORWARD = """
UPDATE inventory_inventorystatus SET stock_state = CASE
    WHEN NOT counts_as_stock THEN ''
    WHEN available_for_issue THEN 'UNRESTRICTED'
    WHEN code = 'IN_TRANSIT' THEN 'IN_TRANSFER'
    WHEN code = 'RETURNED' THEN 'RETURNS'
    WHEN code = 'QUALITY_INSPECTION' THEN 'QUALITY_INSPECTION'
    ELSE 'BLOCKED'
END;
INSERT INTO inventory_inventorystatus
    (id, created_at, updated_at, organization_id, is_active, code, name_en, name_bn, counts_as_stock,
     available_for_issue, is_system, stock_state)
SELECT uuidv7(), now(), now(), id, TRUE, 'QUALITY_INSPECTION', 'Quality inspection', 'মান পরিদর্শন', TRUE, FALSE, TRUE,
       'QUALITY_INSPECTION'
FROM organizations_organization
ON CONFLICT (organization_id, code) DO NOTHING;
SET CONSTRAINTS ALL IMMEDIATE;
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0021_stock_state")]

    operations = [migrations.RunSQL(FORWARD, migrations.RunSQL.noop)]
