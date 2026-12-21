"""CR-101: every organization gets its default pool and grade, and every existing stock row is put in them.

Movements and the lines of posted transactions are append-only. The two triggers that enforce it are switched off for
the backfill only, inside this migration's transaction: a failure rolls the switch back with everything else.
"""

from django.db import migrations

TABLES = (
    "inventory_inventorymovement",
    "inventory_inventorybalance",
    "inventory_transactionline",
    "inventory_stockdocumentline",
    "inventory_stocktransferline",
    "inventory_stockreservation",
)
GUARDS = (
    ("inventory_inventorymovement", "inventory_movement_prevent_mutation"),
    ("inventory_transactionline", "inventory_line_guard"),
)

DEFAULTS = """
INSERT INTO inventory_stockpool
    (id, created_at, updated_at, organization_id, is_active, code, name_en, name_bn, sort, is_default, color)
SELECT uuidv7(), now(), now(), id, TRUE, 'GENERAL', 'General', 'সাধারণ', 0, TRUE, ''
FROM organizations_organization;
INSERT INTO inventory_stockgrade
    (id, created_at, updated_at, organization_id, is_active, code, name_en, name_bn, sort, is_default, value_factor)
SELECT uuidv7(), now(), now(), id, TRUE, 'STANDARD', 'Standard', 'সাধারণ মান', 0, TRUE, 1
FROM organizations_organization;
"""


def _backfill(table: str) -> str:
    return (
        f"UPDATE {table} AS t SET pool_id = p.id, grade_id = g.id "
        "FROM inventory_stockpool AS p, inventory_stockgrade AS g "
        "WHERE p.organization_id = t.organization_id AND p.is_default "
        "AND g.organization_id = t.organization_id AND g.is_default;"
    )


FORWARD = [
    # foreign keys are checked at once: a pending deferred check would refuse the ALTER TABLE below
    "SET CONSTRAINTS ALL IMMEDIATE;",
    DEFAULTS,
    *(f"ALTER TABLE {table} DISABLE TRIGGER {trigger};" for table, trigger in GUARDS),
    *(_backfill(table) for table in TABLES),
    *(f"ALTER TABLE {table} ENABLE TRIGGER {trigger};" for table, trigger in GUARDS),
]


class Migration(migrations.Migration):
    dependencies = [("inventory", "0017_pool_grade")]

    operations = [migrations.RunSQL(sql=FORWARD, reverse_sql=migrations.RunSQL.noop)]
