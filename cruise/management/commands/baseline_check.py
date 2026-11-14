import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

class Command(BaseCommand):
    help = "Read-only check that the 18 submitted tables keep their original columns (in order) and primary keys; prints exact counts and any Part II extension columns."

    def handle(self, *args, **options):
        model = json.loads((Path(__file__).resolve().parents[3] / "sql/baseline_columns.json").read_text())
        failed = []
        with connection.cursor() as cursor:
            cursor.execute("SELECT TABLE_NAME, COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION")
            actual = {}
            for table, column in cursor.fetchall():
                actual.setdefault(table, []).append(column)
            for table in model["tables"]:
                name = table["name"]
                expected = [c["name"] for c in table["columns"]]
                present = actual.get(name, [])
                if present[: len(expected)] != expected:
                    failed.append(f"{name}: missing table or mismatched baseline columns")
                    continue
                extra = present[len(expected):]
                extension_note = f" (+ Part II columns: {', '.join(extra)})" if extra else ""
                cursor.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND CONSTRAINT_NAME='PRIMARY' ORDER BY ORDINAL_POSITION", [name])
                if [r[0] for r in cursor.fetchall()] != table["pk"]:
                    failed.append(f"{name}: primary key differs from submitted model")
                    continue
                # Identifier is a trusted constant from the committed model file.
                cursor.execute("SELECT COUNT(*) FROM `" + name + "`")
                self.stdout.write(f"{name}: {cursor.fetchone()[0]} rows{extension_note}")
        if failed:
            raise CommandError("\n".join(failed))
        self.stdout.write(self.style.SUCCESS("All 18 submitted tables, columns and primary keys match."))
