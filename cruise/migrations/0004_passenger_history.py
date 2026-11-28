from pathlib import Path
from django.db import migrations

SQL_FILE = Path(__file__).resolve().parents[2] / "sql" / "004_passenger_history.sql"


def split_statements(text):
    # Remove SQL comment lines
    lines = text.splitlines()
    text = "\n".join(line for line in lines if not line.strip().startswith("--"))

    # DELIMITER is supported by MySQL Workbench but not by the database driver
    normal_part, rest = text.split("DELIMITER $$")
    routine_part = rest.split("DELIMITER ;")[0]

    statements = []

    for s in normal_part.split(";"):
        if s.strip():
            statements.append(s.strip())

    for s in routine_part.split("$$"):
        if s.strip():
            statements.append(s.strip())

    return statements


UNDO = [
    "DROP PROCEDURE IF EXISTS NTN_GET_PASSENGER_HISTORY",
    "DROP TRIGGER IF EXISTS NTN_PASSENGER_AFTER_DELETE",
    "DROP TRIGGER IF EXISTS NTN_PASSENGER_AFTER_UPDATE",
    "DROP TABLE IF EXISTS NTN_PASSENGER_HISTORY",
]


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("cruise", "0003_payment_date_index"),
    ]

    operations = [
        migrations.RunSQL(
            split_statements(SQL_FILE.read_text()),
            reverse_sql=UNDO
        ),
    ]