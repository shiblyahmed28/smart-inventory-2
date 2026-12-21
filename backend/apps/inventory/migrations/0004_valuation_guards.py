"""The database side of valuation (5.3), reversible: cost layer consumptions are append-only, and an organization's
valuation method does not change once it has stock movements."""

from django.db import migrations

FORWARD = """
CREATE TRIGGER inventory_consumption_prevent_mutation
    BEFORE UPDATE OR DELETE ON inventory_costlayerconsumption
    FOR EACH ROW EXECUTE FUNCTION prevent_mutation();

CREATE FUNCTION inventory_valuation_method_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM inventory_inventorymovement WHERE organization_id = OLD.id) THEN
        RAISE EXCEPTION 'the valuation method of % cannot change once stock has been posted', OLD.code
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_valuation_method_guard
    BEFORE UPDATE OF valuation_method ON organizations_organization
    FOR EACH ROW WHEN (OLD.valuation_method IS DISTINCT FROM NEW.valuation_method)
    EXECUTE FUNCTION inventory_valuation_method_guard();
"""

REVERSE = """
DROP TRIGGER IF EXISTS inventory_valuation_method_guard ON organizations_organization;
DROP FUNCTION IF EXISTS inventory_valuation_method_guard();
DROP TRIGGER IF EXISTS inventory_consumption_prevent_mutation ON inventory_costlayerconsumption;
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0003_valuation")]

    operations = [migrations.RunSQL(sql=FORWARD, reverse_sql=REVERSE)]
