"""Synthetic demonstration data for NTN_CARE_PART2.

These are synthetic records for the course demo. The same builders feed the
``seed_demo`` command and the automated tests so both exercise identical, labelled fixtures.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

PORTS = [  # PORT_ID, name, street, city, state, postal, country, airport, parking
    (1, "Manhattan Cruise Terminal", "711 12th Ave", "New York", "NY", "10019", "USA", "John F. Kennedy International", 950),
    (2, "PortMiami Terminal B", "1015 N America Way", "Miami", "FL", "33132", "USA", "Miami International", 1200),
    (3, "Port Canaveral Terminal 1", "9241 Charles M Rowland Dr", "Cape Canaveral", "FL", "32920", "USA", "Orlando International", 800),
    (4, "Port Everglades Terminal 2", "1850 Eller Dr", "Fort Lauderdale", "FL", "33316", "USA", "Fort Lauderdale-Hollywood", 1000),
    (5, "Boston Flynn Cruiseport", "1 Black Falcon Ave", "Boston", "MA", "02210", "USA", "Logan International", 600),
    (6, "Port of Galveston Terminal 10", "2502 Harborside Dr", "Galveston", "TX", "77550", "USA", "William P. Hobby", 700),
    (7, "Nassau Cruise Port", "Prince George Wharf", "Nassau", None, None, "Bahamas", "Lynden Pindling International", 150),
    (8, "Cozumel Puerta Maya", "Carretera Costera Sur km 4.5", "Cozumel", "Quintana Roo", "77600", "Mexico", "Cozumel International", 200),
    (9, "Bermuda Kings Wharf", "1 Dockyard Rd", "Sandys", None, None, "Bermuda", "L.F. Wade International", 120),
    (10, "Saint John Cruise Terminal", "131 Water St", "Saint John", "New Brunswick", "E2L 0E1", "Canada", "Saint John Airport", 300),
    (11, "Halifax Pier 21", "1055 Marginal Rd", "Halifax", "Nova Scotia", "B3H 4P7", "Canada", "Halifax Stanfield", 350),
    (12, "San Juan Pier 4", "Calle Marina", "San Juan", "PR", "00901", "USA", "Luis Munoz Marin International", 400),
    (13, "St. Maarten Port", "Juancho Yrausquin Blvd", "Philipsburg", None, None, "Sint Maarten", "Princess Juliana International", 90),
    (14, "Grand Cayman Port", "Harbour Dr", "George Town", None, None, "Cayman Islands", "Owen Roberts International", 80),
    (15, "Falmouth Cruise Port", "Pier 1", "Falmouth", None, None, "Jamaica", "Sangster International", 110),
]

STATEROOM_TYPES = [  # id, name, sqft, beds, bathrooms, balconies  (business case table)
    (1, "The Haven Suite", 1000, 6, Decimal("3"), 2),
    (2, "Club Balcony Suite", 800, 4, Decimal("2"), 2),
    (3, "Family Large Balcony", 600, 4, Decimal("2"), 1),
    (4, "Family Balcony", 400, 4, Decimal("1.5"), 1),
    (5, "Oceanview Window", 300, 2, Decimal("1"), 0),
    (6, "Inside Stateroom", 200, 2, Decimal("1"), 0),
    (7, "Studio Stateroom", 150, 1, Decimal("1"), 0),
]

LOCATIONS = ["Forward", "Aft", "Left", "Right"]

# 28 rooms: each type in every location (numbering = type*100 + location index)
STATEROOMS = [(type_id * 100 + i + 1, loc, type_id) for type_id, *_ in STATEROOM_TYPES for i, loc in enumerate(LOCATIONS)]

# base per-night price per type; location adds a step so Forward < Aft < Left < Right
BASE_RATE = {1: Decimal("520"), 2: Decimal("360"), 3: Decimal("290"), 4: Decimal("230"), 5: Decimal("170"), 6: Decimal("120"), 7: Decimal("95")}
LOCATION_STEP = {"Forward": 0, "Aft": 10, "Left": 20, "Right": 30}

PACKAGES = [  # id, name, price, basis, min age   (business case; ages per submitted Part I interpretation)
    (1, "Water and Non-Alcoholic", Decimal("40.00"), "PER_NIGHT", 6),
    (2, "Unlimited Bar", Decimal("80.00"), "PER_NIGHT", 21),
    (3, "Internet 200 minutes / 100 GB", Decimal("150.00"), "PER_TRIP", 6),
    (4, "Unlimited Internet", Decimal("250.00"), "PER_TRIP", 6),
    (5, "Specialty Dining", Decimal("60.00"), "PER_NIGHT", 6),
]

MEALS = [(1, "Breakfast"), (2, "Lunch"), (3, "Dinner"), (4, "Beverages"), (5, "Light food"), (6, "Alcoholic beverages")]

RESTAURANTS = [  # id, name, open, close, floor, specialty, meal ids
    (1, "Common Buffet", time(7, 0), time(21, 0), 6, "N", [1, 2, 3]),
    (2, "Italian Specialty", time(18, 0), time(22, 0), 8, "Y", [3]),
    (3, "Mexican Specialty", time(18, 0), time(22, 0), 7, "Y", [3]),
    (4, "La-carte Continental", time(12, 0), time(20, 0), 6, "Y", [2, 3]),
    (5, "Tokyo Ramen Japanese", time(12, 0), time(20, 0), 5, "Y", [2, 3]),
    (6, "Ming Wok Chinese", time(12, 0), time(20, 0), 5, "Y", [2, 3]),
    (7, "Round Clock Cafe", time(0, 0), time(23, 59), 10, "N", [4, 5]),
    (8, "Pool Bar", time(10, 0), time(22, 0), 10, "N", [6]),
    (9, "Stout Bar", time(10, 0), time(22, 0), 7, "N", [6]),
]

ACTIVITIES = [  # id, name, min age, floors of units
    (1, "Theater", None, [8, 10]), (2, "Casino", 21, [7]), (3, "Library", None, [3, 4]), (4, "Children Play", None, [3]),
    (5, "Gym", 16, [5]), (6, "Outdoor Pool", None, [11]), (7, "Indoor Pool", None, [9]), (8, "Whirlpool", 16, [11, 9]),
    (9, "Steam Room", 18, [9]), (10, "Sauna Room", 18, [9]), (11, "Yoga Room", 12, [5]), (12, "Night Club", 21, [8, 11]),
    (13, "Tennis Court", None, [11]),
]


def trips(today=None):
    """Twelve non-overlapping trips: four already sailed, eight upcoming. (id, start, end, start_port, end_port, stops)."""
    today = today or date.today()
    anchor = datetime.combine(today, time(16, 0))
    plan = [  # offset days from today, nights, start port, end port, [(port, arrive_day_offset, arrive_hour, depart_hour)]
        (-120, 4, 1, 7, [(7, 2, 8, 17)]),
        (-95, 7, 2, 2, [(7, 1, 9, 18), (14, 3, 8, 16), (15, 4, 8, 17)]),
        (-60, 5, 4, 4, [(8, 2, 8, 17), (14, 3, 9, 16)]),
        (-30, 3, 3, 3, [(7, 1, 9, 18)]),
        (12, 4, 1, 9, [(9, 2, 8, 17)]),
        (24, 7, 2, 2, [(12, 2, 8, 18), (13, 3, 8, 17), (7, 5, 9, 17)]),
        (40, 5, 5, 5, [(10, 1, 10, 18), (11, 2, 8, 17)]),
        (52, 3, 3, 3, [(7, 1, 9, 18)]),
        (62, 6, 6, 6, [(8, 2, 8, 17), (15, 3, 9, 16)]),
        (75, 7, 1, 1, [(9, 2, 8, 17), (9, 3, 8, 17)]),   # second Bermuda stop is removed below (unique port per trip)
        (90, 4, 4, 4, [(7, 1, 9, 18), (14, 2, 8, 16)]),
        (104, 10, 2, 1, [(12, 2, 8, 18), (13, 3, 8, 17), (9, 7, 8, 17)]),
    ]
    out = []
    for i, (offset, nights, sp, ep, stops) in enumerate(plan, start=1):
        start = anchor + timedelta(days=offset)
        end = start.replace(hour=8) + timedelta(days=nights)
        seen, clean_stops = set(), []
        for port, day, ah, dh in stops:
            if port in seen:
                continue
            seen.add(port)
            arrive = (start + timedelta(days=day)).replace(hour=ah, minute=0)
            depart = arrive.replace(hour=dh)
            clean_stops.append((port, arrive, depart))
        out.append((100 + i, start, end, sp, ep, clean_stops))
    return out


FIRST = ["Olivia", "Liam", "Emma", "Noah", "Ava", "Mateo", "Sofia", "Lucas", "Mia", "Ethan", "Priya", "Arjun", "Hana", "Kenji", "Zara", "Omar", "Chloe", "Leo", "Nora", "Felix"]
LAST = ["Rivera", "Chen", "Patel", "Okafor", "Schmidt", "Nguyen", "Garcia", "Kim", "Rossi", "Larsen"]
COUNTRIES = [("USA", "NY", "New York", "10001"), ("USA", "FL", "Miami", "33101"), ("Canada", "Ontario", "Toronto", "M5V 2T6"), ("India", "Maharashtra", "Mumbai", "400001"), ("UK", None, "London", "SW1A 1AA")]


def passenger(seq, trip_start, age_years, group_number, trip_id, room, email=True):
    """Deterministic synthetic passenger ``age_years`` old at departure."""
    first, last = FIRST[seq % len(FIRST)], LAST[(seq // len(FIRST) + seq) % len(LAST)]
    country, state, city, postal = COUNTRIES[seq % len(COUNTRIES)]
    birth = trip_start.date().replace(year=trip_start.year - age_years) - timedelta(days=(seq * 37) % 300)
    return {"first_name": first, "last_name": last, "birth_date": birth, "gender": ["Female", "Male", "Unknown"][seq % 3],
            "nationality": country, "email": f"{first.lower()}.{last.lower()}{seq}@example.com" if (email and age_years >= 18) else None,
            "phone": f"+1-555-01{seq:02d}" if age_years >= 18 else None, "street": f"{100 + seq} Harbor St", "city": city,
            "state": state, "postal_code": postal, "country": country, "group_number": group_number, "trip_id": trip_id, "stateroom_number": room}


# Bookings: (trip index 1..12, group type, rooms, passengers as (age, room), packages as (passenger idx, package id), payments as [(amount, method, days before departure)], owner key)
BOOKINGS = [
    (1, "Family", [401], [(41, 401), (39, 401), (9, 401), (4, 401)], [(0, 1), (1, 1), (0, 5)], [("full", "Credit card", 40)], "customer1"),
    (1, "Friends", [502, 503], [(28, 502), (27, 502), (30, 503)], [(0, 2), (1, 2), (2, 4)], [("half", "Debit card", 50), ("rest", "Credit card", 20)], "customer2"),
    (2, "Individual", [701], [(52, 701)], [(0, 3)], [("full", "Bank transfer", 30)], None),
    (2, "Family", [301, 302], [(45, 301), (44, 301), (16, 302), (12, 302), (6, 302)], [(0, 5), (1, 5), (2, 1), (3, 1)], [("full", "Credit card", 35)], "customer1"),
    (3, "Friends", [602], [(23, 602), (22, 602)], [(0, 2), (1, 2)], [("half", "Cash", 25), ("rest", "Credit card", 10)], "customer2"),
    (3, "Other", [101], [(60, 101), (58, 101), (33, 101), (31, 101), (5, 101), (2, 101)], [(0, 4), (1, 4), (2, 2), (3, 2)], [("full", "Bank transfer", 60)], None),
    (4, "Individual", [702], [(35, 702)], [], [("full", "Credit card", 12)], "customer1"),
    (4, "Family", [402], [(38, 402), (37, 402), (7, 402)], [(0, 1), (1, 1), (2, 1)], [("half", "Debit card", 20)], "customer2"),
    (5, "Family", [303], [(40, 303), (38, 303), (10, 303), (3, 303)], [(0, 5), (1, 5)], [("half", "Credit card", 5)], "customer1"),
    (5, "Friends", [504, 601], [(26, 504), (25, 504), (24, 601)], [(0, 2), (1, 2), (2, 2)], [], "customer2"),
    (6, "Family", [201], [(47, 201), (46, 201), (15, 201), (13, 201)], [(0, 4), (1, 4), (2, 3), (3, 3)], [("half", "Bank transfer", 3)], "customer1"),
    (6, "Individual", [703], [(29, 703)], [(0, 1)], [("full", "Credit card", 2)], "customer2"),
    (7, "Other", [102], [(55, 102), (54, 102), (28, 102), (26, 102), (21, 102)], [(0, 5), (1, 5), (2, 2), (4, 2)], [("half", "Credit card", 1)], None),
    (8, "Family", [403, 404], [(42, 403), (40, 403), (14, 404), (11, 404), (4, 404)], [(0, 1), (1, 1)], [], "customer1"),
    (9, "Friends", [603, 604], [(31, 603), (30, 603), (29, 604), (28, 604)], [(0, 3), (1, 3), (2, 3), (3, 3)], [("half", "Debit card", 1)], "customer2"),
    (10, "Individual", [501], [(66, 501)], [(0, 5)], [], "customer1"),
    (11, "Family", [304], [(36, 304), (34, 304), (8, 304), (5, 304)], [(0, 1), (1, 1), (2, 1)], [], "customer2"),
    (12, "Other", [103, 202], [(50, 103), (49, 103), (24, 103), (22, 103), (19, 202), (17, 202)], [(0, 2), (1, 2), (2, 2), (4, 1), (5, 1)], [("half", "Bank transfer", 1)], None),
]

DEMO_ACCOUNTS = {  # email -> (password, first, last, role)   DEMO ONLY; change before any non-local use
    "customer1": ("customer1@example.com", "Demo-Customer-1!", "Olivia", "Rivera", "customer"),
    "customer2": ("customer2@example.com", "Demo-Customer-2!", "Mateo", "Garcia", "customer"),
    "staff": ("staff@care.example.com", "Demo-Staff-2026!", "Sam", "Harbor", "staff"),
    "admin": ("admin@care.example.com", "Demo-Admin-2026!", "Ada", "Captain", "admin"),
}


def build_catalog(cursor, today=None):
    """Insert ports, rooms, rates, packages, dining, activities and trips. Returns the trip list."""
    cursor.executemany("INSERT INTO NTN_PORT (PORT_ID,PORT_NAME,STREET,CITY,STATE,POSTAL_CODE,COUNTRY,NEAREST_AIRPORT,PARKING_SPOTS) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", PORTS)
    cursor.executemany("INSERT INTO NTN_STATEROOM_TYPE (STATEROOM_TYPE_ID,TYPE_NAME,SIZE_SQFT,NUM_BEDS,NUM_BATHROOMS,NUM_BALCONIES) VALUES (%s,%s,%s,%s,%s,%s)", STATEROOM_TYPES)
    cursor.executemany("INSERT INTO NTN_STATEROOM (STATEROOM_NUMBER,LOCATION,STATEROOM_TYPE_ID) VALUES (%s,%s,%s)", STATEROOMS)
    cursor.executemany("INSERT INTO NTN_PACKAGE (PACKAGE_ID,PACKAGE_NAME,PACKAGE_PRICE,PRICE_BASIS,MIN_AGE) VALUES (%s,%s,%s,%s,%s)", PACKAGES)
    cursor.executemany("INSERT INTO NTN_MEAL (MEAL_ID,MEAL_NAME) VALUES (%s,%s)", MEALS)
    cursor.executemany("INSERT INTO NTN_RESTAURANT (RESTAURANT_ID,RESTAURANT_NAME,OPEN_TIME,CLOSE_TIME,FLOOR,IN_SPECIALTY_PKG) VALUES (%s,%s,%s,%s,%s,%s)", [r[:6] for r in RESTAURANTS])
    cursor.executemany("INSERT INTO NTN_RESTAURANT_MEAL (RESTAURANT_ID,MEAL_ID) VALUES (%s,%s)", [(r[0], m) for r in RESTAURANTS for m in r[6]])
    cursor.executemany("INSERT INTO NTN_ACTIVITY (ACTIVITY_ID,ACTIVITY_NAME,MIN_AGE) VALUES (%s,%s,%s)", [a[:3] for a in ACTIVITIES])
    units, unit_id = [], 0
    for a in ACTIVITIES:
        for floor in a[3]:
            unit_id += 1
            units.append((unit_id, floor, a[0]))
    cursor.executemany("INSERT INTO NTN_ACTIVITY_UNIT (UNIT_ID,FLOOR,ACTIVITY_ID) VALUES (%s,%s,%s)", units)
    trip_rows = trips(today)
    cursor.executemany("INSERT INTO NTN_TRIP (TRIP_ID,START_DATETIME,END_DATETIME,END_PORT_ID,START_PORT_ID) VALUES (%s,%s,%s,%s,%s)",
                       [(t[0], t[1], t[2], t[4], t[3]) for t in trip_rows])
    cursor.executemany("INSERT INTO NTN_TRIP_PORT (TRIP_ID,PORT_ID,ARRIVAL_DATETIME,DEPARTURE_DATETIME) VALUES (%s,%s,%s,%s)",
                       [(t[0], s[0], s[1], s[2]) for t in trip_rows for s in t[5]])
    rates = []
    for i, t in enumerate(trip_rows):
        season = Decimal(1) + Decimal(i % 4) * Decimal("0.05")   # trip-to-trip variation
        for number, loc, type_id in STATEROOMS:
            rates.append((t[0], number, ((BASE_RATE[type_id] + LOCATION_STEP[loc]) * season).quantize(Decimal("0.01"))))
    cursor.executemany("INSERT INTO NTN_TRIP_ROOM_RATE (TRIP_ID,STATEROOM_NUMBER,PRICE_PER_NIGHT) VALUES (%s,%s,%s)", rates)
    cursor.executemany("INSERT INTO NTN_TRIP_RESTAURANT (TRIP_ID,RESTAURANT_ID) VALUES (%s,%s)",
                       [(t[0], r[0]) for i, t in enumerate(trip_rows) for r in RESTAURANTS if (r[0] + i) % 7 != 0])
    cursor.executemany("INSERT INTO NTN_TRIP_ACTIVITY (TRIP_ID,ACTIVITY_ID) VALUES (%s,%s)",
                       [(t[0], a[0]) for i, t in enumerate(trip_rows) for a in ACTIVITIES if (a[0] + i) % 5 != 0])
    return trip_rows


def build_bookings(cursor, trip_rows, owners, today=None):
    """Insert groups, rooms, passengers, package snapshots and payments. ``owners`` maps key -> user id."""
    from . import services
    today = today or date.today()
    next_pid, next_pay = 1, 1
    group_numbers = {}
    rate_lookup = {}
    cursor.execute("SELECT TRIP_ID, STATEROOM_NUMBER, PRICE_PER_NIGHT FROM NTN_TRIP_ROOM_RATE")
    for t, r, p in cursor.fetchall():
        rate_lookup[(int(t), int(r))] = p
    packages = {p[0]: p for p in PACKAGES}
    seq = 0
    for (trip_idx, gtype, rooms, pax, pkgs, pays, owner_key) in BOOKINGS:
        trip = trip_rows[trip_idx - 1]
        trip_id, start, end = trip[0], trip[1], trip[2]
        g = group_numbers[trip_id] = group_numbers.get(trip_id, 0) + 1
        owner = owners.get(owner_key) if owner_key else None
        cursor.execute("INSERT INTO NTN_GROUP (GROUP_NUMBER,GROUP_TYPE,TRIP_ID,OWNER_USER_ID,BOOKING_REQUEST_ID,CREATED_AT) VALUES (%s,%s,%s,%s,%s,%s)",
                       [g, gtype, trip_id, owner, f"seed-{trip_id}-{g}" if owner else None, start - timedelta(days=70)])
        cursor.executemany("INSERT INTO NTN_GROUP_STATEROOM (GROUP_NUMBER,TRIP_ID,STATEROOM_NUMBER,PRICE_PER_NIGHT) VALUES (%s,%s,%s,%s)",
                           [(g, trip_id, r, rate_lookup[(trip_id, r)]) for r in rooms])
        ids = []
        for age, room in pax:
            seq += 1
            p = passenger(seq, start, age, g, trip_id, room)
            cursor.execute("""INSERT INTO NTN_PASSENGER (PASSENGER_ID,FIRST_NAME,LAST_NAME,BIRTH_DATE,GENDER,NATIONALITY,EMAIL,PHONE,STREET,CITY,STATE,POSTAL_CODE,COUNTRY,GROUP_NUMBER,TRIP_ID,STATEROOM_NUMBER)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                           [next_pid, p["first_name"], p["last_name"], p["birth_date"], p["gender"], p["nationality"], p["email"], p["phone"],
                            p["street"], p["city"], p["state"], p["postal_code"], p["country"], g, trip_id, room])
            ids.append(next_pid)
            next_pid += 1
        for idx, pk_id in pkgs:
            pk = packages[pk_id]
            cursor.execute("INSERT INTO NTN_PASSENGER_PACKAGE (PASSENGER_ID,PACKAGE_ID,PURCHASE_DATE,UNIT_PRICE_AT_PURCHASE,PRICE_BASIS_AT_PURCHASE) VALUES (%s,%s,%s,%s,%s)",
                           [ids[idx], pk_id, (start - timedelta(days=45)).date(), pk[2], pk[3]])
        bill = services.compute_bill(cursor, {"TRIP_ID": trip_id, "START_DATETIME": start, "END_DATETIME": end}, g)
        total, paid = bill["total"], Decimal("0")
        for kind, method, days_before in pays:
            amount = {"full": total, "half": (total / 2).quantize(Decimal("0.01")), "rest": total - paid}[kind]
            if amount <= 0:
                continue
            when = (start - timedelta(days=days_before)).date()
            if when > today:
                when = today
            cursor.execute("INSERT INTO NTN_PAYMENT (PAYMENT_ID,PAYMENT_DATE,PAYMENT_AMOUNT,PAYMENT_METHOD,GROUP_NUMBER,TRIP_ID,REQUEST_ID,RECORDED_BY_USER_ID) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                           [next_pay, when, amount, method, g, trip_id, f"seed-pay-{next_pay}", owner])
            paid += amount
            next_pay += 1
    cursor.execute("UPDATE NTN_ID_SEQUENCE SET NEXT_VALUE=%s WHERE SEQ_NAME='PASSENGER_ID'", [next_pid])
    cursor.execute("UPDATE NTN_ID_SEQUENCE SET NEXT_VALUE=%s WHERE SEQ_NAME='PAYMENT_ID'", [next_pay])


def ensure_accounts():
    """Create the four demo accounts if missing. Returns {key: user id}."""
    from accounts.models import EmployeeApplication, User
    ids = {}
    for key, (email, password, first, last, role) in DEMO_ACCOUNTS.items():
        user = User.objects.filter(email=email).first()
        if user is None:
            if role == "admin":
                user = User.objects.create_superuser(email, password, first_name=first, last_name=last)
            else:
                user = User.objects.create_user(email, password, first_name=first, last_name=last)
            if role == "staff":
                user.is_staff = True
                user.save(update_fields=["is_staff"])
                EmployeeApplication.objects.get_or_create(user=user, defaults={"job_title": "Guest services agent", "employee_code": "CARE-0001",
                                                                               "status": EmployeeApplication.APPROVED})
        ids[key] = user.pk
    return ids
