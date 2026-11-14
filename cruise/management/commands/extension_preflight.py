from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = ("Read-only preflight before applying cruise migration 0002 to a database that already holds "
            "Part I rows: reports anything the new constraints would reject. Nothing is modified.")

    CHECKS = [
        ("Staterooms booked by two groups on one trip (new unique key)",
         "SELECT TRIP_ID, STATEROOM_NUMBER, COUNT(*) FROM NTN_GROUP_STATEROOM GROUP BY TRIP_ID, STATEROOM_NUMBER HAVING COUNT(*) > 1"),
        ("Payments with a non-positive amount (new CHECK)", "SELECT PAYMENT_ID, PAYMENT_AMOUNT FROM NTN_PAYMENT WHERE PAYMENT_AMOUNT <= 0"),
        ("Package price basis values outside PER_NIGHT/PER_TRIP (allowlist)", "SELECT PACKAGE_ID, PRICE_BASIS FROM NTN_PACKAGE WHERE PRICE_BASIS NOT IN ('PER_NIGHT','PER_TRIP')"),
        ("Groups without a website owner (stay staff-only until linked)", "SELECT COUNT(*) FROM NTN_GROUP WHERE NOT EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS c WHERE c.TABLE_SCHEMA=DATABASE() AND c.TABLE_NAME='NTN_GROUP' AND c.COLUMN_NAME='OWNER_USER_ID') OR OWNER_USER_ID IS NULL"),
    ]

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='NTN_TRIP_ROOM_RATE'")
            self.stdout.write("Extension 0002 applied: " + ("yes" if cursor.fetchone()[0] else "no"))
            for label, sql in self.CHECKS:
                try:
                    cursor.execute(sql)
                    rows = cursor.fetchall()
                except Exception as exc:   # column may not exist before the migration
                    self.stdout.write(f"{label}: skipped ({type(exc).__name__})")
                    continue
                self.stdout.write(f"{label}: {rows if rows else 'none'}")
