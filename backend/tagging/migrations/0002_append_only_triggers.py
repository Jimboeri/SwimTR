"""Database-level guard: TagEvents and Reviews can never be updated or deleted.

This backs up the model-level check, so history stays intact even for bulk queryset
updates, raw SQL or admin actions.
"""

from django.db import migrations

TABLES = ["tagging_tagevent", "tagging_review"]

FUNCTION = """
CREATE OR REPLACE FUNCTION swimtr_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


def trigger_sql(table: str) -> str:
    return (
        f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION swimtr_reject_change();"
    )


def drop_trigger_sql(table: str) -> str:
    return f"DROP TRIGGER IF EXISTS {table}_append_only ON {table};"


class Migration(migrations.Migration):
    dependencies = [("tagging", "0001_initial")]

    operations = [
        migrations.RunSQL(FUNCTION, "DROP FUNCTION IF EXISTS swimtr_reject_change();"),
        *[migrations.RunSQL(trigger_sql(t), drop_trigger_sql(t)) for t in TABLES],
    ]
