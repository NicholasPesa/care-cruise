from datetime import date, timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase, override_settings

from cruise import services
from cruise.tests.base import clear_ntn, make_user, passenger, seed_catalog, upcoming_trip


class BookingServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trips = seed_catalog()
        cls.trip = upcoming_trip(cls.trips)
        cls.trip_id = cls.trip[0]
        cls.alice = make_user("alice@example.com")
        cls.bob = make_user("bob@example.com")
        cls.staff = make_user("staff@example.com", staff=True)

    def count(self, table, where="1=1", params=()):
        with connection.cursor() as c:
            c.execute("SELECT COUNT(*) FROM `" + table + "` WHERE " + where, params)
            return c.fetchone()[0]

    def book(self, user=None, rooms=(401,), pax=None, request_id="a" * 32, group_type="Family"):
        pax = pax if pax is not None else [passenger(35, 401), passenger(4, 401)]
        return services.create_booking(user or self.alice, self.trip_id, group_type, rooms, pax, request_id)

    # --- creation, pricing and rules

    def test_booking_creates_linked_rows_and_bill(self):
        trip_id, group, replayed = self.book()
        self.assertFalse(replayed)
        self.assertEqual(self.count("NTN_GROUP", "TRIP_ID=%s AND GROUP_NUMBER=%s AND OWNER_USER_ID=%s", [trip_id, group, self.alice.pk]), 1)
        self.assertEqual(self.count("NTN_GROUP_STATEROOM", "TRIP_ID=%s AND GROUP_NUMBER=%s", [trip_id, group]), 1)
        self.assertEqual(self.count("NTN_PASSENGER", "TRIP_ID=%s AND GROUP_NUMBER=%s AND STATEROOM_NUMBER=401", [trip_id, group]), 2)
        with connection.cursor() as c:
            trip = services.lock_trip(c, trip_id)
            bill = services.compute_bill(c, trip, group)
        nights = services.trip_nights(trip)
        rate = Decimal("230.00") * Decimal("1.00")   # Family Balcony, Forward, trip index 5 → season factor 1.00
        self.assertEqual(bill["room_total"], rate * nights)        # the 4-year-old is free
        self.assertEqual(bill["balance"], bill["total"])
        self.assertEqual(bill["payment_count"], 0)

    def test_age_boundaries_fare_and_beds(self):
        """4 = free, no bed; 5 = bed + fare (provisional assumption, configurable); 6 = package eligible; 20/21 = bar."""
        trip_id, group, _ = self.book(rooms=(601,), pax=[passenger(30, 601), passenger(5, 601)])   # Inside stateroom, 2 beds
        with connection.cursor() as c:
            trip = services.lock_trip(c, trip_id)
            bill = services.compute_bill(c, trip, group)
        self.assertEqual(len([l for l in bill["lines"] if l["charge"] > 0]), 2, "age five pays the fare under the default assumption")
        with self.assertRaisesMessage(services.ValidationFailed, "beds"):
            self.book(user=self.bob, rooms=(602,), pax=[passenger(30, 602), passenger(5, 602), passenger(5, 602)], request_id="b" * 32)
        # under-5 does not consume a bed
        services.create_booking(self.bob, self.trip_id, "Family", (602,), [passenger(30, 602), passenger(31, 602), passenger(4, 602)], "c" * 32)

    @override_settings(CARE_FARE_MIN_AGE=6)
    def test_fare_age_is_configurable(self):
        trip_id, group, _ = self.book(rooms=(601,), pax=[passenger(30, 601), passenger(5, 601)])
        with connection.cursor() as c:
            bill = services.compute_bill(c, services.lock_trip(c, trip_id), group)
        self.assertEqual(len([l for l in bill["lines"] if l["charge"] > 0]), 1)

    def test_package_age_rules_and_snapshot(self):
        trip_id, group, _ = self.book(rooms=(301,), pax=[passenger(20, 301), passenger(21, 301), passenger(6, 301), passenger(5, 301)])
        with connection.cursor() as c:
            c.execute("SELECT PASSENGER_ID FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s ORDER BY PASSENGER_ID", [trip_id, group])
            p20, p21, p6, p5 = [r[0] for r in c.fetchall()]
        with self.assertRaisesMessage(services.ValidationFailed, "requires age 21+"):
            services.purchase_package(self.alice, trip_id, group, p20, 2)
        services.purchase_package(self.alice, trip_id, group, p21, 2)
        services.purchase_package(self.alice, trip_id, group, p6, 1)
        with self.assertRaisesMessage(services.ValidationFailed, "requires age 6+"):
            services.purchase_package(self.alice, trip_id, group, p5, 1)
        with connection.cursor() as c:   # catalog price change must not change the bill
            c.execute("UPDATE NTN_PACKAGE SET PACKAGE_PRICE=999 WHERE PACKAGE_ID=1")
            bill = services.compute_bill(c, services.lock_trip(c, trip_id), group)
        nights = services.trip_nights({"START_DATETIME": self.trip[1], "END_DATETIME": self.trip[2]})
        self.assertEqual(bill["package_total"], Decimal("80") * nights + Decimal("40") * nights)

    def test_validation_rejects_bad_input(self):
        with self.assertRaises(services.ValidationFailed):
            self.book(pax=[passenger(30, 401, birth_date=date.today() + timedelta(days=1))])
        with self.assertRaises(services.ValidationFailed):
            self.book(pax=[passenger(30, 999)])                    # room not selected
        with self.assertRaises(services.ValidationFailed):
            self.book(rooms=(9999,), pax=[passenger(30, 9999)])   # not offered on trip
        with self.assertRaises(services.ValidationFailed):
            self.book(pax=[passenger(30, 401, email="not-an-email")])
        with self.assertRaises(services.ValidationFailed):
            self.book(group_type="Gang")
        self.assertEqual(self.count("NTN_GROUP"), 0)

    def test_departed_trip_cannot_be_booked(self):
        past = [t for t in self.trips if t[1].date() < date.today()][0]
        with self.assertRaisesMessage(services.ValidationFailed, "already departed"):
            services.create_booking(self.alice, past[0], "Family", (401,), [passenger(30, 401)], "d" * 32)

    # --- atomicity

    def test_failure_rolls_back_everything(self):
        """A failing passenger insert (too-long field passing the pre-check) leaves no group/room rows."""
        with self.assertRaises(Exception):
            self.book(pax=[passenger(30, 401, nationality="x" * 31)])
        self.assertEqual(self.count("NTN_GROUP"), 0)
        self.assertEqual(self.count("NTN_GROUP_STATEROOM"), 0)
        self.assertEqual(self.count("NTN_PASSENGER"), 0)
        self.assertEqual(self.count("NTN_REQUEST_LOG"), 0)

    # --- idempotency

    def test_duplicate_submission_creates_one_booking(self):
        first = self.book(request_id="e" * 32)
        second = self.book(request_id="e" * 32)
        self.assertEqual(first[:2], second[:2])
        self.assertTrue(second[2])
        self.assertEqual(self.count("NTN_GROUP"), 1)
        with self.assertRaises(services.Conflict):   # same id, different payload
            self.book(request_id="e" * 32, group_type="Friends")

    def test_duplicate_payment_is_recorded_once(self):
        trip_id, group, _ = self.book()
        p1 = services.record_payment(self.alice, trip_id, group, "100.00", "Credit card", "f" * 32)
        p2 = services.record_payment(self.alice, trip_id, group, "100.00", "Credit card", "f" * 32)
        self.assertEqual(p1[0], p2[0]); self.assertTrue(p2[1])
        self.assertEqual(self.count("NTN_PAYMENT"), 1)
        with self.assertRaises(services.Conflict):
            services.record_payment(self.alice, trip_id, group, "50.00", "Credit card", "f" * 32)

    def test_replay_after_delete_is_rejected(self):
        trip_id, group, _ = self.book(request_id="g" * 32)
        services.delete_booking(self.alice, trip_id, group)
        self.assertEqual(self.count("NTN_GROUP"), 0)
        with self.assertRaisesMessage(services.Conflict, "later deleted"):
            self.book(request_id="g" * 32)

    # --- payments and freeze

    def test_payment_rules_and_paid_freeze(self):
        trip_id, group, _ = self.book()
        with connection.cursor() as c:
            bill = services.compute_bill(c, services.lock_trip(c, trip_id), group)
        with self.assertRaises(services.ValidationFailed):
            services.record_payment(self.alice, trip_id, group, "-5", "Debit card", "h" * 32)
        with self.assertRaises(services.ValidationFailed):
            services.record_payment(self.alice, trip_id, group, bill["total"] + 1, "Debit card", "i" * 32)
        services.record_payment(self.alice, trip_id, group, "50.00", "Debit card", "j" * 32)
        with self.assertRaisesMessage(services.ValidationFailed, "locked"):
            services.add_passenger(self.alice, trip_id, group, passenger(22, 401))
        with self.assertRaisesMessage(services.ValidationFailed, "locked"):
            services.delete_booking(self.alice, trip_id, group)
        with connection.cursor() as c:
            c.execute("SELECT PASSENGER_ID FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s ORDER BY PASSENGER_ID", [trip_id, group])
            pid = c.fetchone()[0]
        current = passenger(35, 401, phone="+1-555-9999")
        current["birth_date"] = date.today() - timedelta(days=365 * 35 + 40)
        services.update_passenger(self.alice, trip_id, group, pid, current)   # contact-only edit allowed
        current["birth_date"] = date.today() - timedelta(days=365 * 10)
        with self.assertRaisesMessage(services.ValidationFailed, "locked"):
            services.update_passenger(self.alice, trip_id, group, pid, current)
        services.record_payment(self.alice, trip_id, group, bill["total"] - 50, "Debit card", "k" * 32)
        with self.assertRaisesMessage(services.ValidationFailed, "fully paid"):
            services.record_payment(self.alice, trip_id, group, "1.00", "Debit card", "l" * 32)

    # --- ownership

    def test_other_customer_cannot_touch_booking(self):
        trip_id, group, _ = self.book()
        for call in (lambda: services.add_passenger(self.bob, trip_id, group, passenger(22, 401)),
                     lambda: services.record_payment(self.bob, trip_id, group, "10", "Debit card", "m" * 32),
                     lambda: services.delete_booking(self.bob, trip_id, group),
                     lambda: services.purchase_package(self.bob, trip_id, group, 1, 1)):
            with self.assertRaises(services.NotFound):
                call()
        services.add_passenger(self.staff, trip_id, group, passenger(22, 401))   # staff may manage any booking
        self.assertEqual(self.count("NTN_PASSENGER"), 3)

    def test_historical_rows_without_owner_are_staff_only(self):
        with connection.cursor() as c:
            c.execute("INSERT INTO NTN_GROUP (GROUP_NUMBER, GROUP_TYPE, TRIP_ID) VALUES (77, 'Other', %s)", [self.trip_id])
        with self.assertRaises(services.NotFound):
            services.require_access(self.alice, {"OWNER_USER_ID": None})
        services.require_access(self.staff, {"OWNER_USER_ID": None})

    # --- room changes and delete

    def test_room_add_remove_and_release_on_delete(self):
        trip_id, group, _ = self.book()
        services.add_room(self.alice, trip_id, group, 402)
        with self.assertRaises(services.Conflict):
            services.create_booking(self.bob, trip_id, "Friends", (402,), [passenger(30, 402)], "n" * 32)
        with self.assertRaisesMessage(services.ValidationFailed, "Move the passengers"):
            services.remove_room(self.alice, trip_id, group, 401)
        services.remove_room(self.alice, trip_id, group, 402)
        services.delete_booking(self.alice, trip_id, group)
        services.create_booking(self.bob, trip_id, "Friends", (401,), [passenger(30, 401)], "o" * 32)   # room released

    def test_staff_rate_ordering_and_trip_overlap(self):
        with connection.cursor() as c:
            with self.assertRaisesMessage(services.ValidationFailed, "must not be cheaper"):
                services.validate_rate_ordering(c, self.trip_id, 404, Decimal("1.00"))   # Right cheaper than Forward
            services.validate_rate_ordering(c, self.trip_id, 404, Decimal("5000.00"))
            services.lock_schedule(c)
            with self.assertRaisesMessage(services.ValidationFailed, "already sailing"):
                services.validate_trip_window(c, 999, self.trip[1], self.trip[2], exclude_self=False)
            services.validate_trip_window(c, self.trip_id, self.trip[1], self.trip[2], exclude_self=True)

    # --- passenger history (triggers + stored procedure, sql/004_passenger_history.sql)

    def test_passenger_history_triggers(self):
        from cruise import repository
        trip_id, group, _ = self.book()
        with connection.cursor() as c:
            c.execute("SELECT PASSENGER_ID FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s ORDER BY PASSENGER_ID", [trip_id, group])
            adult_id, child_id = [row[0] for row in c.fetchall()]

        services.update_passenger(self.alice, trip_id, group, adult_id, passenger(35, 401, first_name="Changed"))
        services.delete_passenger(self.alice, trip_id, group, child_id)

        history = repository.passenger_history(trip_id, group)   # calls the stored procedure
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["action"], "DELETE")         # newest first
        self.assertEqual(history[1]["action"], "UPDATE")
        self.assertEqual(history[1]["old_name"], "Test Age35")   # the name before the edit was saved
        # a normal query still works after CALL
        self.assertEqual(self.count("NTN_PASSENGER", "TRIP_ID=%s AND GROUP_NUMBER=%s", [trip_id, group]), 1)
