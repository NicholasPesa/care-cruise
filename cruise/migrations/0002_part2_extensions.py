from pathlib import Path
from django.db import migrations

SQL = (Path(__file__).resolve().parents[2] / "sql" / "002_part2_extensions.sql").read_text()

class Migration(migrations.Migration):
    """Additive Part II extensions (ownership, rates, room assignment, snapshots, idempotency).

    atomic=False because MySQL DDL commits implicitly. Irreversible by design: never drop
    booking data on rollback. Use the extension_preflight management command to check existing rows.
    """
    atomic = False
    dependencies = [("cruise", "0001_submitted_baseline"), ("accounts", "0001_initial")]
    operations = [migrations.RunSQL(SQL)]
