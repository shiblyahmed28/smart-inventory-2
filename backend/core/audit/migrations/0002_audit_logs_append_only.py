"""`prevent_mutation()`: the shared trigger function for append-only tables (docs/DATABASE.md §7).

Used here for `audit_auditlog`; 5.1 attaches it to the ledger tables.
"""

from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION prevent_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'rows of % are append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER audit_auditlog_prevent_mutation
    BEFORE UPDATE OR DELETE ON audit_auditlog
    FOR EACH ROW EXECUTE FUNCTION prevent_mutation();
"""

REVERSE = """
DROP TRIGGER IF EXISTS audit_auditlog_prevent_mutation ON audit_auditlog;
DROP FUNCTION IF EXISTS prevent_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]

    operations = [migrations.RunSQL(sql=FORWARD, reverse_sql=REVERSE)]
