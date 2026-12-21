from django.db import migrations

TABLES = ("analytics_monthlysnapshot", "analytics_snapshotline", "analytics_snapshotplace")

FORWARD = """
CREATE FUNCTION analytics_snapshot_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'a monthly snapshot is immutable: % on % is not allowed', TG_OP, TG_TABLE_NAME;
END
$$;
""" + "".join(
    f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
    "FOR EACH ROW EXECUTE FUNCTION analytics_snapshot_immutable();\n"
    for table in TABLES
)

REVERSE = "".join(f"DROP TRIGGER {table}_immutable ON {table};\n" for table in TABLES) + (
    "DROP FUNCTION analytics_snapshot_immutable();"
)


class Migration(migrations.Migration):
    dependencies = [("analytics", "0003_monthly_snapshots")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
