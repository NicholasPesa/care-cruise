from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import EmployeeApplication
from cruise import services
from cruise.tests.base import make_user, passenger, seed_catalog, upcoming_trip

User = get_user_model()


class AccountAndRoleTests(TestCase):
    def test_registration_login_logout_and_hashing(self):
        r = self.client.post(reverse("register"), {"email": "New@Example.com", "first_name": "N", "last_name": "U",
                                                   "password1": "Strong-pass-9087", "password2": "Strong-pass-9087", "is_staff": "on"})
        self.assertEqual(r.status_code, 302)
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_staff, "posting is_staff must be ignored")
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.client.logout()
        self.assertEqual(self.client.post(reverse("login"), {"username": "new@example.com", "password": "wrong"}).status_code, 200)
        self.assertEqual(self.client.post(reverse("login"), {"username": "new@example.com", "password": "Strong-pass-9087"}).status_code, 302)
        self.assertEqual(self.client.get(reverse("my_bookings")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("my_bookings")).status_code, 302)

    def test_login_throttle(self):
        make_user("t@example.com")
        for _ in range(8):
            self.client.post(reverse("login"), {"username": "t@example.com", "password": "nope"})
        r = self.client.post(reverse("login"), {"username": "t@example.com", "password": "Pw-for-tests-123"})
        self.assertContains(r, "Too many failed", status_code=200)

    def test_login_redirect_staff_vs_customer(self):
        make_user("cust@example.com")
        make_user("emp2@example.com", staff=True)
        login = {"password": "Pw-for-tests-123"}
        # customer -> account page, which still shows their bookings table
        r = self.client.post(reverse("login"), {"username": "cust@example.com", **login})
        self.assertRedirects(r, reverse("dashboard"))
        self.assertContains(self.client.get(reverse("dashboard")), "<h2 class=\"mb-3\">My bookings</h2>", html=False)
        self.client.post(reverse("logout"))
        # staff -> staff overview; their account page has no bookings table (the My bookings link stays)
        r = self.client.post(reverse("login"), {"username": "emp2@example.com", **login})
        self.assertRedirects(r, reverse("staff"))
        page = self.client.get(reverse("dashboard"))
        self.assertNotContains(page, "<h2 class=\"mb-3\">My bookings</h2>", html=False)
        self.assertContains(page, reverse("my_bookings"))
        self.client.post(reverse("logout"))
        # ?next=... still wins
        r = self.client.post(reverse("login") + "?next=" + reverse("my_bookings"), {"username": "emp2@example.com", **login})
        self.assertRedirects(r, reverse("my_bookings"))

    def test_employee_registration_requires_admin_approval(self):
        r = self.client.post(reverse("register_employee"), {"email": "emp@example.com", "first_name": "E", "last_name": "M",
                                                            "password1": "Strong-pass-9087", "password2": "Strong-pass-9087",
                                                            "job_title": "Agent", "employee_code": "CARE-9", "justification": ""})
        self.assertEqual(r.status_code, 302)
        emp = User.objects.get(email="emp@example.com")
        self.assertFalse(emp.is_staff)
        self.assertEqual(self.client.get(reverse("staff")).status_code, 302)           # redirected to login: not staff
        app = EmployeeApplication.objects.get(user=emp)
        self.assertEqual(self.client.post(reverse("review_application", args=[app.pk]), {"decision": "APPROVED"}).status_code, 302)
        emp.refresh_from_db(); self.assertFalse(emp.is_staff, "non-admins cannot approve")
        admin = make_user("admin@example.com", superuser=True)
        self.client.force_login(admin)
        self.client.post(reverse("review_application", args=[app.pk]), {"decision": "APPROVED", "review_note": "ok"})
        emp.refresh_from_db(); self.assertTrue(emp.is_staff)
        self.client.force_login(emp)
        self.assertEqual(self.client.get(reverse("staff")).status_code, 200)

    def test_customer_cannot_open_staff_pages_or_api(self):
        self.client.force_login(make_user("c@example.com"))
        for name in ("staff", "staff_bookings", "staff_payments", "analytics"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)
        self.assertEqual(self.client.get(reverse("table_list", args=["ports"])).status_code, 302)
        self.assertEqual(self.client.get(reverse("api_analytics")).status_code, 403)
        self.assertEqual(self.client.get(reverse("applications")).status_code, 302)


class BookingPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trips = seed_catalog()
        cls.trip = upcoming_trip(cls.trips)
        cls.alice = make_user("alice@example.com")
        cls.bob = make_user("bob@example.com")
        cls.staff = make_user("staff@example.com", staff=True)

    def test_public_catalog_pages(self):
        for url in (reverse("home"), reverse("trips"), reverse("catalog"), reverse("trip_detail", args=[self.trip[0]]), reverse("api_trips")):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse("trip_detail", args=[999999])).status_code, 404)
        r = self.client.get(reverse("trips") + "?q=' OR 1=1 --")   # parameterized search, no injection
        self.assertContains(r, "No matching trips")

    def test_browser_booking_flow_and_ownership(self):
        self.client.force_login(self.alice)
        url = reverse("book_trip", args=[self.trip[0]])
        rid = self.client.get(url).context["form"]["request_id"].value()
        p = passenger(30, 401)
        data = {"group_type": "Family", "rooms": ["401"], "request_id": rid, "p-TOTAL_FORMS": "1", "p-INITIAL_FORMS": "0",
                "p-MIN_NUM_FORMS": "1", "p-MAX_NUM_FORMS": "12"}
        data.update({f"p-0-{k}": ("" if v is None else v) for k, v in p.items()})
        data["p-0-first_name"] = "<script>alert(1)</script>"
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302, r.context["formset"].errors if r.context else r.content)
        detail = r["Location"]
        page = self.client.get(detail)
        self.assertContains(page, "&lt;script&gt;alert(1)&lt;/script&gt;")   # autoescaped XSS payload
        self.assertNotContains(page, "<script>alert(1)</script>")
        r2 = self.client.post(url, data)                                        # duplicate submission → same booking
        self.assertEqual(r2["Location"], detail)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(detail).status_code, 404)              # other customer cannot see it
        self.assertEqual(self.client.get("/api/v1" + detail.replace("/trips/", "/trips/", 1)).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(detail).status_code, 200)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.alice)
        trip_id, group, _ = services.create_booking(self.alice, self.trip[0], "Family", (401,), [passenger(30, 401)], "z" * 32)
        r = client.post(reverse("pay", args=[trip_id, group]), {"amount": "10", "method": "Debit card", "request_id": "y" * 32})
        self.assertEqual(r.status_code, 403)

    def test_json_payment_endpoint(self):
        self.client.force_login(self.alice)
        trip_id, group, _ = services.create_booking(self.alice, self.trip[0], "Family", (401,), [passenger(30, 401)], "x" * 32)
        url = reverse("api_payments", args=[trip_id, group])
        r = self.client.post(url, {"amount": "25.00", "method": "Debit card", "request_id": "w" * 32}, content_type="application/json")
        self.assertEqual(r.status_code, 201)
        r = self.client.post(url, {"amount": "25.00", "method": "Debit card", "request_id": "w" * 32}, content_type="application/json")
        self.assertEqual(r.status_code, 200); self.assertTrue(r.json()["replayed"])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url, {"amount": "1", "method": "Debit card", "request_id": "v" * 32}, content_type="application/json").status_code, 404)

    def test_staff_crud_pages(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("table_list", args=["ports"])).status_code, 200)
        r = self.client.post(reverse("table_create", args=["ports"]), {"PORT_ID": "50", "PORT_NAME": "Test Port", "STREET": "1 Pier", "CITY": "X", "STATE": "",
                                                                       "POSTAL_CODE": "", "COUNTRY": "USA", "NEAREST_AIRPORT": "XA", "PARKING_SPOTS": "5"})
        self.assertContains(r, "USA ports need a state")
        r = self.client.post(reverse("table_create", args=["ports"]), {"PORT_ID": "50", "PORT_NAME": "Test Port", "STREET": "1 Pier", "CITY": "X", "STATE": "NY",
                                                                       "POSTAL_CODE": "", "COUNTRY": "USA", "NEAREST_AIRPORT": "XA", "PARKING_SPOTS": "5"})
        self.assertEqual(r.status_code, 302)
        r = self.client.post(reverse("table_edit", args=["ports", "50"]), {"PORT_NAME": "Renamed Port", "STREET": "1 Pier", "CITY": "X", "STATE": "NY",
                                                                           "POSTAL_CODE": "", "COUNTRY": "USA", "NEAREST_AIRPORT": "XA", "PARKING_SPOTS": "6"})
        self.assertEqual(r.status_code, 302)
        self.assertContains(self.client.get(reverse("table_list", args=["ports"])), "Renamed Port")
        r = self.client.post(reverse("table_delete", args=["ports", "1"]), follow=True)        # referenced by trips
        self.assertContains(r, "still referenced")
        r = self.client.post(reverse("table_delete", args=["ports", "50"]), follow=True)
        self.assertNotContains(r, "Renamed Port")
        self.assertContains(self.client.get(reverse("analytics")), 'id="chart-monthly_revenue"')
        self.assertEqual(self.client.get(reverse("api_analytics")).status_code, 200)

    def test_analytics_fills_missing_months(self):
        from cruise.analytics import fill_missing_months
        rows = [{"month": "2026-11", "bookings": 2}, {"month": "2027-02", "bookings": 1}]
        self.assertEqual(fill_missing_months(rows, "bookings"), [
            {"month": "2026-11", "bookings": 2}, {"month": "2026-12", "bookings": 0},
            {"month": "2027-01", "bookings": 0}, {"month": "2027-02", "bookings": 1}])
        self.assertEqual(fill_missing_months([], "revenue"), [])
