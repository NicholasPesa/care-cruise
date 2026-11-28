from pathlib import Path
from django.db import migrations

SQL = (Path(__file__).resolve().parents[2] / "sql" / "003_payment_date_index.sql").read_text()


class Migration(migrations.Migration):
    """Add an index on NTN_PAYMENT (PAYMENT_DATE, PAYMENT_ID) for the payment ledger page."""
    atomic = False
    dependencies = [("cruise", "0002_part2_extensions")]
    operations = [migrations.RunSQL(SQL, reverse_sql="DROP INDEX `NTN_PAYMENT_DATE_IX` ON `NTN_PAYMENT`;")]
