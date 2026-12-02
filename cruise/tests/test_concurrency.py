"""Real multi-connection tests: each thread uses its own MySQL connection (Django connections are thread-local)."""
import logging
import threading
import time

from django.db import connection, transaction
from django.test import TransactionTestCase

from cruise import services
from cruise.tests.base import clear_ntn, make_user, passenger, seed_catalog, upcoming_trip


class ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        clear_ntn()
        self.trips = seed_catalog()
        self.trip = upcoming_trip(self.trips)
        self.alice = make_user("alice@example.com")
        self.bob = make_user("bob@example.com")

    def tearDown(self):
        clear_ntn()

    def _run_threads(self, targets):
        results, errors = {}, {}

        def wrap(name, fn):
            def run():
                try:
                    results[name] = fn()
                except Exception as exc:       # noqa: BLE001 - recorded for assertions
                    errors[name] = exc
                finally:
                    connection.close()
            return run

        threads = [threading.Thread(target=wrap(n, f)) for n, f in targets.items()]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        return results, errors

    def test_two_customers_racing_for_the_last_room(self):
        barrier = threading.Barrier(2)

        def attempt(user, rid):
            def go():
                barrier.wait()
                return services.create_booking(user, self.trip[0], "Friends", (701,), [passenger(30, 701)], rid)
            return go

        results, errors = self._run_threads({"alice": attempt(self.alice, "a" * 32), "bob": attempt(self.bob, "b" * 32)})
        self.assertEqual(len(results), 1, f"exactly one winner expected: {results} {errors}")
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(list(errors.values())[0], services.Conflict)
        with connection.cursor() as c:
            c.execute("SELECT COUNT(*) FROM NTN_GROUP_STATEROOM WHERE TRIP_ID=%s AND STATEROOM_NUMBER=701", [self.trip[0]])
            self.assertEqual(c.fetchone()[0], 1)

    def test_concurrent_partial_payments_never_exceed_balance(self):
        trip_id, group, _ = services.create_booking(self.alice, self.trip[0], "Friends", (601,), [passenger(30, 601)], "c" * 32)
        with connection.cursor() as c:
            total = services.compute_bill(c, services.lock_trip(c, trip_id), group)["total"]
        barrier = threading.Barrier(2)

        def pay(rid):
            def go():
                barrier.wait()
                return services.record_payment(self.alice, trip_id, group, total, "Debit card", rid)
            return go

        results, errors = self._run_threads({"p1": pay("d" * 32), "p2": pay("e" * 32)})
        self.assertEqual(len(results), 1, f"{results} {errors}")
        self.assertIsInstance(list(errors.values())[0], services.ValidationFailed)
        with connection.cursor() as c:
            c.execute("SELECT COALESCE(SUM(PAYMENT_AMOUNT),0) FROM NTN_PAYMENT WHERE TRIP_ID=%s AND GROUP_NUMBER=%s", [trip_id, group])
            self.assertEqual(c.fetchone()[0], total)

    def test_real_deadlock_is_detected_and_retried(self):
        """Two sessions lock the same two trip rows in opposite order: MySQL raises 1213 for one of them,
        run_with_retry rolls that attempt back and retries, and both sessions finish."""
        t1, t2 = self.trips[4][0], self.trips[5][0]
        barrier = threading.Barrier(2)
        attempts = {"a": 0, "b": 0}

        def session(name, first, second):
            def work(cursor):
                attempts[name] += 1
                services.lock_trip(cursor, first)
                if attempts[name] == 1:
                    barrier.wait(timeout=10)     # both hold their first lock before asking for the second
                    time.sleep(0.2)
                services.lock_trip(cursor, second)
                return name
            return lambda: services.run_with_retry(work)

        with self.assertLogs("care.services", level="WARNING") as logs:
            results, errors = self._run_threads({"a": session("a", t1, t2), "b": session("b", t2, t1)})
        self.assertEqual(errors, {}, errors)
        self.assertEqual(set(results.values()), {"a", "b"})
        self.assertTrue(any("mysql 1213" in line for line in logs.output), logs.output)
        self.assertEqual(sum(attempts.values()), 3, "one session needed exactly one retry")

    def test_retry_gives_up_after_bounded_attempts(self):
        t1 = self.trips[4][0]
        stop = threading.Event()

        def holder():
            with transaction.atomic():
                with connection.cursor() as c:
                    services.lock_trip(c, t1)
                    stop.wait(timeout=40)

        held = threading.Thread(target=lambda: (holder(), connection.close()))
        held.start()
        time.sleep(0.3)
        started = time.monotonic()
        with self.assertLogs("care.services", level="WARNING"):
            with self.assertRaises(services.Retryable):
                services.run_with_retry(lambda c: services.lock_trip(c, t1), attempts=2)
        stop.set(); held.join()
        self.assertLess(time.monotonic() - started, 40)
