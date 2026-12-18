"""Database-level guard: NotSafeAtClose rows can never be updated or deleted, like
TagEvents, Reviews and EntryActiveChanges (events/migrations/0008)."""

from django.db import migrations

TABLE = "events_notsafeatclose"

# Same function as tagging 0002; CREATE OR REPLACE keeps this migration independent.
FUNCTION = """
CREATE OR REPLACE FUNCTION swimtr_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [("events", "0011_close_acknowledgement")]

    operations = [
        migrations.RunSQL(FUNCTION, migrations.RunSQL.noop),
        migrations.RunSQL(
            f"CREATE TRIGGER {TABLE}_append_only BEFORE UPDATE OR DELETE ON {TABLE} "
            f"FOR EACH ROW EXECUTE FUNCTION swimtr_reject_change();",
            f"DROP TRIGGER IF EXISTS {TABLE}_append_only ON {TABLE};",
        ),
    ]
