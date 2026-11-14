"""Shared fixtures: synthetic catalog in the MySQL test database (test_NTN_CARE_PART2)."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import connection

from cruise import demo_data

User = get_user_model()

NTN_TABLES_IN_DELETE_ORDER = [
    "NTN_PASSENGER_PACKAGE", "NTN_PAYMENT", "NTN_PASSENGER", "NTN_GROUP_STATEROOM", "NTN_GROUP", "NTN_REQUEST_LOG",
    "NTN_TRIP_ROOM_RATE", "NTN_TRIP_PORT", "NTN_TRIP_ACTIVITY", "NTN_TRIP_RESTAURANT", "NTN_TRIP",
    "NTN_RESTAURANT_MEAL", "NTN_RESTAURANT", "NTN_MEAL", "NTN_ACTIVITY_UNIT", "NTN_ACTIVITY",
    "NTN_STATEROOM", "NTN_STATEROOM_TYPE", "NTN_PACKAGE", "NTN_PORT",
]


def seed_catalog():
    with connection.cursor() as cursor:
        trips = demo_data.build_catalog(cursor)
    return trips


def clear_ntn():
    with connection.cursor() as cursor:
        for table in NTN_TABLES_IN_DELETE_ORDER:   # constant identifiers
            cursor.execute("DELETE FROM `" + table + "`")
        cursor.execute("UPDATE NTN_ID_SEQUENCE SET NEXT_VALUE=1")


def make_user(email, password="Pw-for-tests-123", staff=False, superuser=False):
    if superuser:
        return User.objects.create_superuser(email, password)
    user = User.objects.create_user(email, password)
    if staff:
        user.is_staff = True
        user.save()
    return user


def passenger(age, room, **overrides):
    """Synthetic passenger dict as the booking form would supply it; ``age`` is years at the trip start."""
    base = {"first_name": "Test", "last_name": f"Age{age}", "birth_date": date.today() - timedelta(days=365 * age + 40),
            "gender": "Unknown", "nationality": "USA", "email": "", "phone": "", "street": "1 Test St", "city": "Testville",
            "state": "NY", "postal_code": "10001", "country": "USA", "stateroom_number": room}
    base.update(overrides)
    return base


def upcoming_trip(trips):
    """First seeded trip that departs in the future (trip index 5 → id 105)."""
    return [t for t in trips if t[1].date() > date.today()][0]
