"""POSTED -> REVERSED only with its own reversal: the link must name a REVERSAL of the same organization whose
`reverses` points back (phase 5 audit). Replaces the function of 0002; the trigger stays. The command that hardens
the database role is `harden_privileges` (0002 names it wrongly)."""

from django.db import migrations

GUARD = """
CREATE OR REPLACE FUNCTION inventory_transaction_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.state <> 'DRAFT' THEN
            RAISE EXCEPTION 'inventory transaction % is % and can not be deleted: post a reversal instead',
                OLD.number, OLD.state USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN OLD;
    END IF;

    IF OLD.state = 'DRAFT' THEN
        IF NEW.state NOT IN ('DRAFT', 'POSTED', 'CANCELLED') THEN
            RAISE EXCEPTION 'inventory transaction %: a draft becomes POSTED or CANCELLED, not %',
                OLD.number, NEW.state USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.state = 'POSTED' AND NEW.state = 'REVERSED'
       AND OLD.reversed_by_id IS NULL AND NEW.reversed_by_id IS NOT NULL
       AND (to_jsonb(NEW) - 'state' - 'reversed_by_id' - 'updated_at' - 'updated_by_id')
           = (to_jsonb(OLD) - 'state' - 'reversed_by_id' - 'updated_at' - 'updated_by_id'){link} THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'inventory transaction % is % and is immutable: only POSTED -> REVERSED (with reversed_by) is allowed',
        OLD.number, OLD.state USING ERRCODE = 'restrict_violation';
END;
$$;
"""

LINK = """
       AND EXISTS (
           SELECT 1 FROM inventory_inventorytransaction r
           WHERE r.id = NEW.reversed_by_id AND r.reverses_id = OLD.id
             AND r.organization_id = OLD.organization_id AND r.txn_type = 'REVERSAL'
       )"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0007_location_identifiers")]
    operations = [migrations.RunSQL(GUARD.replace("{link}", LINK), reverse_sql=GUARD.replace("{link}", ""))]
