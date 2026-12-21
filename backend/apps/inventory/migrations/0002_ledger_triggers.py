"""Ledger protection in the database (docs/DATABASE.md §7), reversible.

* `inventory_inventorymovement`: the shared `prevent_mutation()` function (audit.0002) refuses every UPDATE and DELETE.
* `inventory_inventorytransaction`: a DRAFT is free to change and may be deleted; a POSTED one changes only by the
  single step POSTED -> REVERSED that sets `reversed_by_id` (every other column, compared as a whole row, must stay
  equal; `updated_at` / `updated_by_id` may move); REVERSED and CANCELLED rows never change and none is deleted.
* `inventory_transactionline`: the lines of a transaction that is not a DRAFT can not be inserted, changed or deleted.

A TRUNCATE is not blocked here (a trigger would break Django's test flush, D-043 (5)); production removes the
privilege instead: `python manage.py harden_ledger_privileges` (docs/DEPLOY.md).
"""

from django.db import migrations

FORWARD = """
CREATE TRIGGER inventory_movement_prevent_mutation
    BEFORE UPDATE OR DELETE ON inventory_inventorymovement
    FOR EACH ROW EXECUTE FUNCTION prevent_mutation();

CREATE FUNCTION inventory_transaction_guard() RETURNS trigger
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
           = (to_jsonb(OLD) - 'state' - 'reversed_by_id' - 'updated_at' - 'updated_by_id') THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'inventory transaction % is % and is immutable: only POSTED -> REVERSED (with reversed_by) is allowed',
        OLD.number, OLD.state USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER inventory_transaction_guard
    BEFORE UPDATE OR DELETE ON inventory_inventorytransaction
    FOR EACH ROW EXECUTE FUNCTION inventory_transaction_guard();

CREATE FUNCTION inventory_line_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent_state text;
    parent_id uuid;
BEGIN
    FOR parent_id IN
        SELECT DISTINCT t FROM unnest(ARRAY[
            CASE WHEN TG_OP <> 'INSERT' THEN OLD.txn_id END,
            CASE WHEN TG_OP <> 'DELETE' THEN NEW.txn_id END
        ]) AS t WHERE t IS NOT NULL
    LOOP
        SELECT state INTO parent_state FROM inventory_inventorytransaction WHERE id = parent_id;
        IF parent_state IS NOT NULL AND parent_state <> 'DRAFT' THEN
            RAISE EXCEPTION 'the lines of a % inventory transaction are immutable', parent_state
                USING ERRCODE = 'restrict_violation';
        END IF;
    END LOOP;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_line_guard
    BEFORE INSERT OR UPDATE OR DELETE ON inventory_transactionline
    FOR EACH ROW EXECUTE FUNCTION inventory_line_guard();
"""

REVERSE = """
DROP TRIGGER IF EXISTS inventory_line_guard ON inventory_transactionline;
DROP FUNCTION IF EXISTS inventory_line_guard();
DROP TRIGGER IF EXISTS inventory_transaction_guard ON inventory_inventorytransaction;
DROP FUNCTION IF EXISTS inventory_transaction_guard();
DROP TRIGGER IF EXISTS inventory_movement_prevent_mutation ON inventory_inventorymovement;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0001_initial"),
        ("audit", "0002_audit_logs_append_only"),  # creates prevent_mutation()
    ]

    operations = [migrations.RunSQL(sql=FORWARD, reverse_sql=REVERSE)]
