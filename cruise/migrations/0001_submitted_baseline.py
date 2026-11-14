from pathlib import Path
from django.db import migrations

SQL = (Path(__file__).resolve().parents[2] / "sql" / "001_submitted_baseline.sql").read_text()

class Migration(migrations.Migration):
    atomic = False
    initial = True
    dependencies = []
    # Intentionally irreversible: never drop the cruise tables on migration rollback.
    operations = [migrations.RunSQL(SQL)]
