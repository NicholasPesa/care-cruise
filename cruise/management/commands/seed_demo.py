from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from cruise import demo_data


class Command(BaseCommand):
    help = ("Load clearly labelled SYNTHETIC demonstration data and demo accounts into an empty NTN_CARE_PART2. "
            "Never imports or impersonates the team's original Part I records. Refuses to run on a non-empty catalog.")

    def add_arguments(self, parser):
        parser.add_argument("--accounts-only", action="store_true", help="Create/refresh the demo accounts only.")

    def handle(self, *args, **options):
        if getattr(settings, "CARE_PUBLIC_DEMO", False):
            raise CommandError("Use seed_cloud_catalog on the public demo.")
        owners = demo_data.ensure_accounts()
        self.stdout.write("Demo accounts ready: " + ", ".join(v[0] for v in demo_data.DEMO_ACCOUNTS.values()))
        if options["accounts_only"]:
            return
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM NTN_PORT")
                if cursor.fetchone()[0]:
                    self.stdout.write("Catalog tables already contain rows; no data was replaced. The seed only fills an empty database.")
                    return
                trips = demo_data.build_catalog(cursor)
                demo_data.build_bookings(cursor, trips, owners)
        self.stdout.write(self.style.SUCCESS("Synthetic demo data loaded: %d ports, %d staterooms, %d trips, %d bookings." % (
            len(demo_data.PORTS), len(demo_data.STATEROOMS), len(trips), len(demo_data.BOOKINGS))))
