from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_auditlog"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION core_auditlog_block() RETURNS trigger AS $$
                BEGIN
                    RAISE EXCEPTION 'The audit log cannot be changed or deleted.';
                END;
                $$ LANGUAGE plpgsql;

                CREATE TRIGGER core_auditlog_no_change
                BEFORE UPDATE OR DELETE ON core_auditlog
                FOR EACH ROW EXECUTE FUNCTION core_auditlog_block();

                CREATE TRIGGER core_auditlog_no_truncate
                BEFORE TRUNCATE ON core_auditlog
                FOR EACH STATEMENT EXECUTE FUNCTION core_auditlog_block();
            """,
            reverse_sql="""
                DROP TRIGGER core_auditlog_no_truncate ON core_auditlog;
                DROP TRIGGER core_auditlog_no_change ON core_auditlog;
                DROP FUNCTION core_auditlog_block();
            """,
        ),
    ]