from django.core.management.base import BaseCommand
from django.db import connection, transaction
from cruise import demo_data, services


class Command(BaseCommand):
    help = "Load synthetic trips and staff-visible example bookings once. Visitors create their own accounts."

    @transaction.atomic
    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            services.lock_schedule(cursor)
            cursor.execute("SELECT 1 FROM NTN_PORT LIMIT 1")
            if cursor.fetchone():
                self.stdout.write("Catalog already loaded.")
                return
            trips = demo_data.build_catalog(cursor)
            # Ownerless imported groups are already supported and are visible only to staff.
            demo_data.build_bookings(cursor, trips, owners={})
        self.stdout.write("Loaded synthetic cruise data.")
