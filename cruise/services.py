# Business logic for bookings, passengers, packages and payments.
#
# How we handle concurrency (multiple users at the same time):
#   1. Every function that changes data runs inside ONE transaction (transaction.atomic).
#      If anything fails, everything in that transaction is rolled back.
#   2. We lock the rows we are going to change with SELECT ... FOR UPDATE, so two users
#      cannot change the same booking / room at the same time.
#
# How we prevent deadlocks:
#   We always lock tables in the SAME order (never reversed):
#       NTN_APP_LOCK('SHIP_SCHEDULE') -> NTN_TRIP row -> NTN_GROUP row
#       -> NTN_GROUP_STATEROOM / NTN_PACKAGE rows (smallest key first) -> NTN_ID_SEQUENCE row
#   If MySQL still reports a deadlock (error 1213) or a lock wait timeout (error 1205),
#   run_with_retry() runs the whole transaction again (up to 3 times).
#
# SQL injection: every value from the user is passed with %s parameters, never pasted into the SQL string.
import hashlib
import json
import logging
import random
import time
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, OperationalError, connection, transaction

log = logging.getLogger("care.services")

# MySQL error codes
MYSQL_DEADLOCK = 1213
MYSQL_LOCK_WAIT_TIMEOUT = 1205


# ---------------- errors
# The views catch ServiceError and show exc.message to the user.
# status is the HTTP status code the JSON API returns for this error.

class ServiceError(Exception):
    status = 400

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class ValidationFailed(ServiceError):   # bad input
    status = 400


class NotFound(ServiceError):
    status = 404


class Forbidden(ServiceError):
    status = 403


class Conflict(ServiceError):           # e.g. someone else just booked the room
    status = 409


class Retryable(ServiceError):          # still deadlocked after all retries
    status = 503


# ---------------- SQL helpers

def fetch_all(cursor, sql, params=()):
    # run a query and return the rows as a list of dicts: [{"TRIP_ID": 1, ...}, ...]
    cursor.execute(sql, params)
    names = [col[0] for col in cursor.description]
    result = []
    for row in cursor.fetchall():
        result.append(dict(zip(names, row)))
    return result


def fetch_one(cursor, sql, params=()):
    # same as fetch_all but only the first row (or None)
    found = fetch_all(cursor, sql, params)
    if found:
        return found[0]
    return None


def run_with_retry(work, attempts=None):
    # Run work(cursor) inside one transaction.
    # If MySQL reports a deadlock / lock wait timeout, the transaction is rolled back and we try again.
    if not attempts:
        attempts = settings.CARE_DEADLOCK_ATTEMPTS
    for attempt in range(1, attempts + 1):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    return work(cursor)
        except OperationalError as exc:
            code = exc.args[0] if exc.args else None
            if code not in (MYSQL_DEADLOCK, MYSQL_LOCK_WAIT_TIMEOUT):
                raise   # a different database error, don't retry
            if attempt == attempts:
                log.warning("transaction gave up after %s attempts (mysql %s)", attempt, code)
                raise Retryable("The booking system was busy. Nothing was saved; please retry.")
            log.warning("mysql %s on attempt %s; retrying", code, attempt)
            # wait a short random time so the two transactions don't collide again right away
            time.sleep(random.uniform(0.02, 0.15) * attempt)


# ---------------- locks and ids

def lock_schedule(cursor):
    # one row that works as a lock for the whole ship schedule (used when trips are created/changed)
    cursor.execute("SELECT LOCK_NAME FROM NTN_APP_LOCK WHERE LOCK_NAME='SHIP_SCHEDULE' FOR UPDATE")


def lock_trip(cursor, trip_id):
    trip = fetch_one(cursor, """
        SELECT TRIP_ID, START_DATETIME, END_DATETIME, START_PORT_ID, END_PORT_ID
        FROM NTN_TRIP WHERE TRIP_ID=%s FOR UPDATE""", [trip_id])
    if trip is None:
        raise NotFound("Trip not found.")
    return trip


def lock_group(cursor, trip_id, group_number):
    group = fetch_one(cursor, """
        SELECT GROUP_NUMBER, TRIP_ID, GROUP_TYPE, OWNER_USER_ID, BOOKING_REQUEST_ID
        FROM NTN_GROUP WHERE TRIP_ID=%s AND GROUP_NUMBER=%s FOR UPDATE""", [trip_id, group_number])
    if group is None:
        raise NotFound("Booking not found.")
    return group


def next_ids(cursor, seq_name, count=1):
    # Get `count` new ids from our NTN_ID_SEQUENCE table (the row is locked so two users never get the same id)
    cursor.execute("SELECT NEXT_VALUE FROM NTN_ID_SEQUENCE WHERE SEQ_NAME=%s FOR UPDATE", [seq_name])
    row = cursor.fetchone()
    if row is None:
        raise ValidationFailed("Identifier sequence " + seq_name + " is missing.")
    start = int(row[0])
    cursor.execute("UPDATE NTN_ID_SEQUENCE SET NEXT_VALUE=%s WHERE SEQ_NAME=%s", [start + count, seq_name])
    return list(range(start, start + count))


def next_group_number(cursor, trip_id):
    # MAX + 1 is safe here because the caller already locked this trip's row
    cursor.execute("SELECT COALESCE(MAX(GROUP_NUMBER), 0) + 1 FROM NTN_GROUP WHERE TRIP_ID=%s", [trip_id])
    number = int(cursor.fetchone()[0])
    if number > 9999:
        raise ValidationFailed("This trip has no group numbers left.")
    return number


# ---------------- duplicate submit protection
# Each booking / payment form has a hidden random request_id.
# If the same form is submitted twice (double click, refresh), we find the request_id in
# NTN_REQUEST_LOG and return the first result instead of creating a second booking/payment.

def payload_hash(payload):
    # fingerprint of the submitted data, so we can tell if the same request_id was reused with different data
    text = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def check_request(cursor, user_id, operation, request_id, payload):
    # returns the earlier result if this request was already done, otherwise None
    if not request_id:
        raise ValidationFailed("Missing request identifier; reload the form and try again.")
    cursor.execute("""
        SELECT PAYLOAD_HASH, OUTCOME, RESULT_REF FROM NTN_REQUEST_LOG
        WHERE USER_ID=%s AND OPERATION=%s AND REQUEST_ID=%s FOR UPDATE""", [user_id, operation, request_id])
    row = cursor.fetchone()
    if row is None:
        return None   # first time we see this request
    stored_hash, outcome, result_ref = row
    if stored_hash != payload_hash(payload):
        raise Conflict("This request identifier was already used with different data. Reload the form.")
    if outcome == "DELETED":
        raise Conflict("This request already completed and its booking was later deleted.")
    return result_ref


def record_request(cursor, user_id, operation, request_id, payload, result_ref):
    cursor.execute("""
        INSERT INTO NTN_REQUEST_LOG (USER_ID, OPERATION, REQUEST_ID, PAYLOAD_HASH, OUTCOME, RESULT_REF, CREATED_AT)
        VALUES (%s, %s, %s, %s, 'COMPLETED', %s, %s)""",
        [user_id, operation, request_id, payload_hash(payload), result_ref, datetime.now()])


# ---------------- business rules

def trip_nights(trip):
    # number of nights = difference in calendar days, at least 1
    start = trip["START_DATETIME"]
    end = trip["END_DATETIME"]
    return max(1, (end.date() - start.date()).days)


def age_on(birth_date, when):
    # age (in years) on the date `when`
    if isinstance(when, datetime):
        when = when.date()
    years = when.year - birth_date.year
    if (when.month, when.day) < (birth_date.month, birth_date.day):
        years -= 1   # birthday hasn't happened yet that year
    return years


def pays_fare(age):
    return age >= settings.CARE_FARE_MIN_AGE


def uses_bed(age):
    return age >= settings.CARE_BED_MIN_AGE


# (field name, max length) of the required text fields of a passenger
PASSENGER_TEXT_FIELDS = [("first_name", 30), ("last_name", 30), ("nationality", 30),
                         ("street", 50), ("city", 30), ("country", 30)]


def validate_passenger(p, trip):
    # check the passenger again on the server (the form already checks most of this)
    errors = []

    birth_date = p.get("birth_date")
    if not isinstance(birth_date, date):
        errors.append("Birth date is required.")
    else:
        departure = trip["START_DATETIME"].date()
        if birth_date > date.today():
            errors.append("Birth date cannot be in the future.")
        elif birth_date > departure:
            errors.append("Passenger must be born before the trip departs.")
        elif age_on(birth_date, departure) > 120:
            errors.append("Birth date is not plausible.")

    for name, limit in PASSENGER_TEXT_FIELDS:
        label = name.replace("_", " ").capitalize()   # "first_name" -> "First name"
        value = (p.get(name) or "").strip()
        if not value:
            errors.append(label + " is required.")
        elif len(value) > limit:
            errors.append(label + " is too long.")

    if p.get("gender") not in ("Male", "Female", "Unknown"):
        errors.append("Gender must be Male, Female or Unknown.")

    email = (p.get("email") or "").strip()
    if email:
        domain = email.split("@")[-1]
        if "@" not in email or "." not in domain or len(email) > 50:
            errors.append("Email address is not valid.")

    if errors:
        raise ValidationFailed(" ".join(errors))


def _group_rooms(cursor, trip_id, group_number, lock=False):
    sql = """
        SELECT gs.STATEROOM_NUMBER, gs.PRICE_PER_NIGHT, st.NUM_BEDS, st.TYPE_NAME, s.LOCATION
        FROM NTN_GROUP_STATEROOM gs
        JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = gs.STATEROOM_NUMBER
        JOIN NTN_STATEROOM_TYPE st ON st.STATEROOM_TYPE_ID = s.STATEROOM_TYPE_ID
        WHERE gs.TRIP_ID=%s AND gs.GROUP_NUMBER=%s ORDER BY gs.STATEROOM_NUMBER"""
    if lock:
        sql += " FOR UPDATE"
    return fetch_all(cursor, sql, [trip_id, group_number])


def _group_passengers(cursor, trip_id, group_number):
    return fetch_all(cursor, """
        SELECT PASSENGER_ID, FIRST_NAME, LAST_NAME, BIRTH_DATE, STATEROOM_NUMBER
        FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s ORDER BY PASSENGER_ID""", [trip_id, group_number])


def check_capacity(trip, rooms, passengers):
    # Every passenger must be in one of the booked rooms,
    # and a room can't have more guests who need a bed than it has beds.
    beds = {}   # room number -> number of beds
    used = {}   # room number -> guests who need a bed
    for r in rooms:
        number = int(r["STATEROOM_NUMBER"])
        beds[number] = int(r["NUM_BEDS"])
        used[number] = 0

    for p in passengers:
        # passengers from the database use UPPERCASE keys, passengers from the form use lowercase keys
        room = p.get("STATEROOM_NUMBER", p.get("stateroom_number"))
        if room is None or int(room) not in beds:
            raise ValidationFailed("Each passenger must be assigned to one of the booking's staterooms.")
        birth_date = p.get("BIRTH_DATE", p.get("birth_date"))
        if uses_bed(age_on(birth_date, trip["START_DATETIME"])):
            used[int(room)] += 1

    for room in used:
        if used[room] > beds[room]:
            raise ValidationFailed(f"Stateroom {room} has {beds[room]} beds but {used[room]} guests aged "
                                   f"{settings.CARE_BED_MIN_AGE}+ were assigned to it.")


def _payments_total(cursor, trip_id, group_number):
    # returns (total amount paid, number of payments)
    cursor.execute("""SELECT COALESCE(SUM(PAYMENT_AMOUNT), 0), COUNT(*) FROM NTN_PAYMENT
                      WHERE TRIP_ID=%s AND GROUP_NUMBER=%s""", [trip_id, group_number])
    total, count = cursor.fetchone()
    return Decimal(total), int(count)


def compute_bill(cursor, trip, group_number):
    # Build the bill: one line per passenger (room fare) + one line per package bought.
    # Room total, package total and payments are added up separately.
    nights = trip_nights(trip)
    trip_id = trip["TRIP_ID"]

    rooms = {}   # room number -> room row
    for r in _group_rooms(cursor, trip_id, group_number):
        rooms[int(r["STATEROOM_NUMBER"])] = r

    lines = []

    # room fares
    passengers = fetch_all(cursor, """
        SELECT p.PASSENGER_ID, p.FIRST_NAME, p.LAST_NAME, p.BIRTH_DATE, p.STATEROOM_NUMBER
        FROM NTN_PASSENGER p WHERE p.TRIP_ID=%s AND p.GROUP_NUMBER=%s ORDER BY p.PASSENGER_ID""",
        [trip_id, group_number])
    room_total = Decimal("0.00")
    for p in passengers:
        age = age_on(p["BIRTH_DATE"], trip["START_DATETIME"])
        room_number = None
        room = None
        if p["STATEROOM_NUMBER"] is not None:
            room_number = int(p["STATEROOM_NUMBER"])
            room = rooms.get(room_number)

        if room:
            rate = Decimal(room["PRICE_PER_NIGHT"])
        else:
            rate = Decimal("0")
        if room and pays_fare(age):
            charge = rate * nights
        else:
            charge = Decimal("0")   # children under the fare age stay free
        charge = charge.quantize(Decimal("0.01"))
        room_total += charge

        note = ""
        if not pays_fare(age):
            note = f"free: under {settings.CARE_FARE_MIN_AGE}"
        lines.append({"kind": "room", "passenger_id": int(p["PASSENGER_ID"]),
                      "name": p["FIRST_NAME"] + " " + p["LAST_NAME"], "age": age,
                      "room": room_number, "rate": rate, "nights": nights, "charge": charge, "note": note})

    # packages (we use the price saved when the package was bought, if there is one)
    packages = fetch_all(cursor, """
        SELECT pp.PASSENGER_ID, pp.PACKAGE_ID, pk.PACKAGE_NAME, pp.PURCHASE_DATE,
               COALESCE(pp.UNIT_PRICE_AT_PURCHASE, pk.PACKAGE_PRICE) AS UNIT_PRICE,
               COALESCE(pp.PRICE_BASIS_AT_PURCHASE, pk.PRICE_BASIS) AS BASIS,
               p.FIRST_NAME, p.LAST_NAME
        FROM NTN_PASSENGER_PACKAGE pp
        JOIN NTN_PASSENGER p ON p.PASSENGER_ID = pp.PASSENGER_ID
        JOIN NTN_PACKAGE pk ON pk.PACKAGE_ID = pp.PACKAGE_ID
        WHERE p.TRIP_ID=%s AND p.GROUP_NUMBER=%s ORDER BY pp.PASSENGER_ID, pp.PACKAGE_ID""",
        [trip_id, group_number])
    package_total = Decimal("0.00")
    for pk in packages:
        unit = Decimal(pk["UNIT_PRICE"])
        if pk["BASIS"] == "PER_NIGHT":
            charge = unit * nights
            package_nights = nights
        else:   # PER_TRIP
            charge = unit
            package_nights = 1
        charge = charge.quantize(Decimal("0.01"))
        package_total += charge
        lines.append({"kind": "package", "passenger_id": int(pk["PASSENGER_ID"]), "package_id": int(pk["PACKAGE_ID"]),
                      "name": pk["FIRST_NAME"] + " " + pk["LAST_NAME"], "package": pk["PACKAGE_NAME"],
                      "basis": pk["BASIS"], "rate": unit, "nights": package_nights,
                      "charge": charge, "purchase_date": pk["PURCHASE_DATE"]})

    paid, payment_count = _payments_total(cursor, trip_id, group_number)
    total = room_total + package_total
    return {"nights": nights, "lines": lines, "room_total": room_total, "package_total": package_total,
            "total": total, "paid": paid, "payment_count": payment_count, "balance": total - paid,
            "fare_min_age": settings.CARE_FARE_MIN_AGE}


# ---------------- authorization

def require_access(user, group):
    # staff can see every booking, customers only their own
    if user.is_staff:
        return
    owner = group.get("OWNER_USER_ID")
    if owner is None or int(owner) != int(user.pk):
        # we say "not found" (404) instead of "forbidden" so customers can't guess other people's bookings
        raise NotFound("Booking not found.")


def _assert_unpaid(cursor, trip_id, group_number, what):
    # after the first payment the booking can't be changed anymore (except contact details)
    paid, count = _payments_total(cursor, trip_id, group_number)
    if count > 0:
        raise ValidationFailed(f"This booking already has recorded payments, so {what} is locked. "
                               "Contact-only details can still be corrected.")


# ---------------- create a booking

def create_booking(user, trip_id, group_type, room_numbers, passengers, request_id):
    # Creates NTN_GROUP + NTN_GROUP_STATEROOM + NTN_PASSENGER rows in one transaction.
    # passengers is a list of dicts from the passenger form.
    # Returns (trip_id, group_number, replayed) - replayed is True if this was a duplicate submit.
    if group_type not in settings.CARE_GROUP_TYPES:
        raise ValidationFailed("Choose a valid group type.")
    room_numbers = sorted(set(int(r) for r in room_numbers))   # sorted -> we always lock rooms in the same order
    if not room_numbers:
        raise ValidationFailed("Select at least one stateroom.")
    if not passengers:
        raise ValidationFailed("Add at least one passenger.")
    if len(passengers) > settings.CARE_MAX_PASSENGERS_PER_BOOKING:
        raise ValidationFailed("Too many passengers for one booking.")
    payload = {"trip": int(trip_id), "group_type": group_type, "rooms": room_numbers, "passengers": passengers}

    def work(cursor):
        trip = lock_trip(cursor, trip_id)

        # duplicate submit? -> return the booking we created the first time
        earlier = check_request(cursor, user.pk, "CREATE_BOOKING", request_id, payload)
        if earlier:
            t, g = earlier.split("/")
            return int(t), int(g), True

        if trip["START_DATETIME"] <= datetime.now():
            raise ValidationFailed("This trip has already departed and cannot be booked.")
        for p in passengers:
            validate_passenger(p, trip)
            if int(p.get("stateroom_number") or 0) not in room_numbers:
                raise ValidationFailed("Each passenger must be assigned to one of the selected staterooms.")

        # one %s per room, e.g. "IN (%s,%s,%s)" - the room numbers are still passed as parameters
        placeholders = ",".join(["%s"] * len(room_numbers))
        params = [trip_id] + room_numbers

        # lock the rates of the chosen rooms
        rates = fetch_all(cursor, """
            SELECT r.STATEROOM_NUMBER, r.PRICE_PER_NIGHT, st.NUM_BEDS
            FROM NTN_TRIP_ROOM_RATE r
            JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = r.STATEROOM_NUMBER
            JOIN NTN_STATEROOM_TYPE st ON st.STATEROOM_TYPE_ID = s.STATEROOM_TYPE_ID
            WHERE r.TRIP_ID=%s AND r.STATEROOM_NUMBER IN (""" + placeholders + """)
            ORDER BY r.STATEROOM_NUMBER FOR UPDATE""", params)
        if len(rates) != len(room_numbers):
            raise ValidationFailed("One of the selected staterooms is not offered on this trip.")

        # is any chosen room already booked by another group?
        taken = fetch_all(cursor, """
            SELECT STATEROOM_NUMBER FROM NTN_GROUP_STATEROOM
            WHERE TRIP_ID=%s AND STATEROOM_NUMBER IN (""" + placeholders + """)
            ORDER BY STATEROOM_NUMBER FOR UPDATE""", params)
        if taken:
            taken_list = ", ".join(str(int(t["STATEROOM_NUMBER"])) for t in taken)
            raise Conflict(f"Stateroom {taken_list} was just booked by another group. Choose a different room.")

        check_capacity(trip, rates, passengers)

        # 1) the group
        group_number = next_group_number(cursor, trip_id)
        cursor.execute("""
            INSERT INTO NTN_GROUP (GROUP_NUMBER, GROUP_TYPE, TRIP_ID, OWNER_USER_ID, BOOKING_REQUEST_ID, CREATED_AT)
            VALUES (%s, %s, %s, %s, %s, %s)""", [group_number, group_type, trip_id, user.pk, request_id, datetime.now()])

        # 2) the rooms
        room_rows = []
        for r in rates:
            room_rows.append((group_number, trip_id, int(r["STATEROOM_NUMBER"]), r["PRICE_PER_NIGHT"]))
        try:
            cursor.executemany("""INSERT INTO NTN_GROUP_STATEROOM (GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER, PRICE_PER_NIGHT)
                                  VALUES (%s, %s, %s, %s)""", room_rows)
        except IntegrityError:
            # the UNIQUE (TRIP_ID, STATEROOM_NUMBER) constraint is our last protection against double booking
            raise Conflict("A selected stateroom was booked by another group at the same time.")

        # 3) the passengers
        ids = next_ids(cursor, "PASSENGER_ID", len(passengers))
        passenger_rows = []
        for i in range(len(passengers)):
            passenger_rows.append(_passenger_row(ids[i], passengers[i], group_number, trip_id))
        cursor.executemany(INSERT_PASSENGER_SQL, passenger_rows)

        record_request(cursor, user.pk, "CREATE_BOOKING", request_id, payload, f"{int(trip_id)}/{group_number}")
        return int(trip_id), group_number, False

    return run_with_retry(work)


INSERT_PASSENGER_SQL = """
    INSERT INTO NTN_PASSENGER (PASSENGER_ID, FIRST_NAME, LAST_NAME, BIRTH_DATE, GENDER, NATIONALITY,
        EMAIL, PHONE, STREET, CITY, STATE, POSTAL_CODE, COUNTRY, GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""


def _optional(p, key):
    # optional text field: strip spaces, empty -> None (NULL in the database)
    value = (p.get(key) or "").strip()
    if value == "":
        return None
    return value


def _passenger_row(pid, p, group_number, trip_id):
    # values for INSERT_PASSENGER_SQL, in the same order as the columns
    return (pid, p["first_name"].strip(), p["last_name"].strip(), p["birth_date"], p["gender"],
            p["nationality"].strip(), _optional(p, "email"), _optional(p, "phone"), p["street"].strip(),
            p["city"].strip(), _optional(p, "state"), _optional(p, "postal_code"), p["country"].strip(),
            group_number, trip_id, int(p["stateroom_number"]))


# ---------------- change a booking
# Every function locks the trip and then the group first (same lock order everywhere).

def add_passenger(user, trip_id, group_number, p):
    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "adding passengers")
        validate_passenger(p, trip)
        rooms = _group_rooms(cursor, trip_id, group_number, lock=True)
        existing = _group_passengers(cursor, trip_id, group_number)
        if len(existing) >= settings.CARE_MAX_PASSENGERS_PER_BOOKING:
            raise ValidationFailed("Too many passengers for one booking.")
        check_capacity(trip, rooms, existing + [p])
        pid = next_ids(cursor, "PASSENGER_ID")[0]
        cursor.execute(INSERT_PASSENGER_SQL, _passenger_row(pid, p, group_number, trip_id))
        return pid
    return run_with_retry(work)


def update_passenger(user, trip_id, group_number, passenger_id, p):
    # Contact details can always be changed.
    # Birth date and room change the price, so they can only be changed before the first payment.
    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        current = fetch_one(cursor, """SELECT * FROM NTN_PASSENGER
                                       WHERE PASSENGER_ID=%s AND TRIP_ID=%s AND GROUP_NUMBER=%s FOR UPDATE""",
                            [passenger_id, trip_id, group_number])
        if current is None:
            raise NotFound("Passenger not found.")
        validate_passenger(p, trip)

        birth_date_changed = p["birth_date"] != current["BIRTH_DATE"]
        room_changed = int(p["stateroom_number"]) != int(current["STATEROOM_NUMBER"] or 0)
        if birth_date_changed or room_changed:
            _assert_unpaid(cursor, trip_id, group_number, "changing a birth date or stateroom")
            rooms = _group_rooms(cursor, trip_id, group_number, lock=True)
            others = []
            for x in _group_passengers(cursor, trip_id, group_number):
                if int(x["PASSENGER_ID"]) != int(passenger_id):
                    others.append(x)
            check_capacity(trip, rooms, others + [p])

        cursor.execute("""
            UPDATE NTN_PASSENGER SET FIRST_NAME=%s, LAST_NAME=%s, BIRTH_DATE=%s, GENDER=%s, NATIONALITY=%s,
                EMAIL=%s, PHONE=%s, STREET=%s, CITY=%s, STATE=%s, POSTAL_CODE=%s, COUNTRY=%s, STATEROOM_NUMBER=%s
            WHERE PASSENGER_ID=%s""",
            [p["first_name"].strip(), p["last_name"].strip(), p["birth_date"], p["gender"], p["nationality"].strip(),
             _optional(p, "email"), _optional(p, "phone"), p["street"].strip(), p["city"].strip(),
             _optional(p, "state"), _optional(p, "postal_code"), p["country"].strip(), int(p["stateroom_number"]),
             passenger_id])
        return passenger_id
    return run_with_retry(work)


def delete_passenger(user, trip_id, group_number, passenger_id):
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "removing passengers")
        existing = _group_passengers(cursor, trip_id, group_number)
        found = False
        for x in existing:
            if int(x["PASSENGER_ID"]) == int(passenger_id):
                found = True
        if not found:
            raise NotFound("Passenger not found.")
        if len(existing) == 1:
            raise ValidationFailed("A booking needs at least one passenger. Delete the whole booking instead.")
        cursor.execute("DELETE FROM NTN_PASSENGER_PACKAGE WHERE PASSENGER_ID=%s", [passenger_id])
        cursor.execute("DELETE FROM NTN_PASSENGER WHERE PASSENGER_ID=%s AND TRIP_ID=%s AND GROUP_NUMBER=%s",
                       [passenger_id, trip_id, group_number])
        return True
    return run_with_retry(work)


def add_room(user, trip_id, group_number, stateroom_number):
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "adding staterooms")
        rate = fetch_one(cursor, """SELECT PRICE_PER_NIGHT FROM NTN_TRIP_ROOM_RATE
                                    WHERE TRIP_ID=%s AND STATEROOM_NUMBER=%s FOR UPDATE""", [trip_id, stateroom_number])
        if rate is None:
            raise ValidationFailed("That stateroom is not offered on this trip.")
        booked = fetch_one(cursor, """SELECT 1 AS x FROM NTN_GROUP_STATEROOM
                                      WHERE TRIP_ID=%s AND STATEROOM_NUMBER=%s FOR UPDATE""", [trip_id, stateroom_number])
        if booked:
            raise Conflict("That stateroom is already booked on this trip.")
        try:
            cursor.execute("""INSERT INTO NTN_GROUP_STATEROOM (GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER, PRICE_PER_NIGHT)
                              VALUES (%s, %s, %s, %s)""", [group_number, trip_id, stateroom_number, rate["PRICE_PER_NIGHT"]])
        except IntegrityError:
            raise Conflict("That stateroom was booked by another group at the same time.")
        return True
    return run_with_retry(work)


def remove_room(user, trip_id, group_number, stateroom_number):
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "removing staterooms")
        rooms = _group_rooms(cursor, trip_id, group_number, lock=True)
        room_numbers = [int(r["STATEROOM_NUMBER"]) for r in rooms]
        if int(stateroom_number) not in room_numbers:
            raise NotFound("That stateroom is not part of this booking.")
        if len(rooms) == 1:
            raise ValidationFailed("A booking needs at least one stateroom.")
        cursor.execute("""SELECT COUNT(*) FROM NTN_PASSENGER
                          WHERE TRIP_ID=%s AND GROUP_NUMBER=%s AND STATEROOM_NUMBER=%s""",
                       [trip_id, group_number, stateroom_number])
        if cursor.fetchone()[0] > 0:
            raise ValidationFailed("Move the passengers out of this stateroom before removing it.")
        cursor.execute("DELETE FROM NTN_GROUP_STATEROOM WHERE TRIP_ID=%s AND GROUP_NUMBER=%s AND STATEROOM_NUMBER=%s",
                       [trip_id, group_number, stateroom_number])
        return True
    return run_with_retry(work)


def purchase_package(user, trip_id, group_number, passenger_id, package_id):
    # We save the package price at the time of purchase, so later price changes don't change this bill.
    # The age check uses the passenger's age on the departure day.
    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "buying packages")
        passenger = fetch_one(cursor, """SELECT PASSENGER_ID, BIRTH_DATE FROM NTN_PASSENGER
                                         WHERE PASSENGER_ID=%s AND TRIP_ID=%s AND GROUP_NUMBER=%s""",
                              [passenger_id, trip_id, group_number])
        if passenger is None:
            raise NotFound("Passenger not found.")
        package = fetch_one(cursor, """SELECT PACKAGE_ID, PACKAGE_NAME, PACKAGE_PRICE, PRICE_BASIS, MIN_AGE
                                       FROM NTN_PACKAGE WHERE PACKAGE_ID=%s FOR UPDATE""", [package_id])
        if package is None:
            raise NotFound("Package not found.")
        age = age_on(passenger["BIRTH_DATE"], trip["START_DATETIME"])
        min_age = int(package["MIN_AGE"])
        if age < min_age:
            raise ValidationFailed(f'{package["PACKAGE_NAME"]} requires age {min_age}+ at departure; this passenger is {age}.')
        if package["PRICE_BASIS"] not in settings.CARE_PACKAGE_BASES:
            raise ValidationFailed("This package has an unsupported price basis; ask staff to correct the catalog.")
        already = fetch_one(cursor, "SELECT 1 AS x FROM NTN_PASSENGER_PACKAGE WHERE PASSENGER_ID=%s AND PACKAGE_ID=%s",
                            [passenger_id, package_id])
        if already:
            raise ValidationFailed("This passenger already has that package.")
        cursor.execute("""
            INSERT INTO NTN_PASSENGER_PACKAGE (PASSENGER_ID, PACKAGE_ID, PURCHASE_DATE, UNIT_PRICE_AT_PURCHASE, PRICE_BASIS_AT_PURCHASE)
            VALUES (%s, %s, %s, %s, %s)""",
            [passenger_id, package_id, date.today(), package["PACKAGE_PRICE"], package["PRICE_BASIS"]])
        return True
    return run_with_retry(work)


def remove_package(user, trip_id, group_number, passenger_id, package_id):
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "removing packages")
        # the JOIN makes sure the passenger really belongs to this booking
        cursor.execute("""
            DELETE pp FROM NTN_PASSENGER_PACKAGE pp JOIN NTN_PASSENGER p ON p.PASSENGER_ID = pp.PASSENGER_ID
            WHERE pp.PASSENGER_ID=%s AND pp.PACKAGE_ID=%s AND p.TRIP_ID=%s AND p.GROUP_NUMBER=%s""",
            [passenger_id, package_id, trip_id, group_number])
        if cursor.rowcount == 0:
            raise NotFound("Package purchase not found.")
        return True
    return run_with_retry(work)


def delete_booking(user, trip_id, group_number):
    # Delete an unpaid booking (children first because of the foreign keys).
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "deleting the booking")
        cursor.execute("""DELETE pp FROM NTN_PASSENGER_PACKAGE pp JOIN NTN_PASSENGER p ON p.PASSENGER_ID = pp.PASSENGER_ID
                          WHERE p.TRIP_ID=%s AND p.GROUP_NUMBER=%s""", [trip_id, group_number])
        cursor.execute("DELETE FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s", [trip_id, group_number])
        cursor.execute("DELETE FROM NTN_GROUP_STATEROOM WHERE TRIP_ID=%s AND GROUP_NUMBER=%s", [trip_id, group_number])
        cursor.execute("DELETE FROM NTN_GROUP WHERE TRIP_ID=%s AND GROUP_NUMBER=%s", [trip_id, group_number])
        # mark the original booking request as deleted, so re-submitting the old form doesn't bring it back
        if group.get("BOOKING_REQUEST_ID") and group.get("OWNER_USER_ID") is not None:
            cursor.execute("""UPDATE NTN_REQUEST_LOG SET OUTCOME='DELETED'
                              WHERE USER_ID=%s AND OPERATION='CREATE_BOOKING' AND REQUEST_ID=%s""",
                           [int(group["OWNER_USER_ID"]), group["BOOKING_REQUEST_ID"]])
        return True
    return run_with_retry(work)


# ---------------- payments

def record_payment(user, trip_id, group_number, amount, method, request_id, payment_date=None):
    # Add one (simulated) payment. Returns (payment_id, replayed).
    try:
        amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    except Exception:
        raise ValidationFailed("Enter a valid amount.")
    if amount <= 0:
        raise ValidationFailed("Payment amount must be positive.")
    if method not in settings.CARE_PAYMENT_METHODS:
        raise ValidationFailed("Choose a valid payment method.")
    if not payment_date:
        payment_date = date.today()
    payload = {"trip": int(trip_id), "group": int(group_number), "amount": str(amount),
               "method": method, "date": str(payment_date)}

    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)

        # duplicate submit? -> return the payment we recorded the first time
        earlier = check_request(cursor, user.pk, "RECORD_PAYMENT", request_id, payload)
        if earlier:
            return int(earlier), True

        bill = compute_bill(cursor, trip, group_number)
        if bill["balance"] <= 0:
            raise ValidationFailed("This booking is fully paid; no further payment is due.")
        if amount > bill["balance"]:
            raise ValidationFailed(f'Amount exceeds the outstanding balance of ${bill["balance"]:.2f}.')
        pid = next_ids(cursor, "PAYMENT_ID")[0]
        cursor.execute("""
            INSERT INTO NTN_PAYMENT (PAYMENT_ID, PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, GROUP_NUMBER, TRIP_ID,
                                     REQUEST_ID, RECORDED_BY_USER_ID)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [pid, payment_date, amount, method, group_number, trip_id, request_id, user.pk])
        record_request(cursor, user.pk, "RECORD_PAYMENT", request_id, payload, str(pid))
        return pid, False

    return run_with_retry(work)


# ---------------- staff: trips and room rates

# room price within the same type must go up in this order: Forward <= Aft <= Left <= Right
LOCATION_ORDER = ["Forward", "Aft", "Left", "Right"]


def validate_trip_window(cursor, trip_id, start, end, exclude_self):
    # We only have one ship, so two trips can't overlap. (Caller holds the SHIP_SCHEDULE lock.)
    if end <= start:
        raise ValidationFailed("The trip must end after it starts.")
    if (end.date() - start.date()).days < 1:
        raise ValidationFailed("A bookable trip needs at least one night.")
    sql = "SELECT TRIP_ID FROM NTN_TRIP WHERE START_DATETIME < %s AND END_DATETIME > %s"
    params = [end, start]
    if exclude_self:   # when editing a trip, don't compare it with itself
        sql += " AND TRIP_ID <> %s"
        params.append(trip_id)
    sql += " ORDER BY TRIP_ID LIMIT 1"
    clash = fetch_one(cursor, sql, params)
    if clash:
        raise ValidationFailed(f'The ship is already sailing trip {int(clash["TRIP_ID"])} during that window.')


def validate_rate_ordering(cursor, trip_id, stateroom_number, price):
    # Check the LOCATION_ORDER price rule against the other rooms of the same type on this trip.
    room = fetch_one(cursor, "SELECT LOCATION, STATEROOM_TYPE_ID FROM NTN_STATEROOM WHERE STATEROOM_NUMBER=%s",
                     [stateroom_number])
    if room is None:
        raise ValidationFailed("Unknown stateroom.")
    if room["LOCATION"] not in LOCATION_ORDER:
        return
    others = fetch_all(cursor, """
        SELECT s.LOCATION, r.PRICE_PER_NIGHT FROM NTN_TRIP_ROOM_RATE r
        JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = r.STATEROOM_NUMBER
        WHERE r.TRIP_ID=%s AND s.STATEROOM_TYPE_ID=%s AND r.STATEROOM_NUMBER<>%s""",
        [trip_id, room["STATEROOM_TYPE_ID"], stateroom_number])
    mine = LOCATION_ORDER.index(room["LOCATION"])
    for other in others:
        if other["LOCATION"] not in LOCATION_ORDER:
            continue
        theirs = LOCATION_ORDER.index(other["LOCATION"])
        other_price = Decimal(other["PRICE_PER_NIGHT"])
        if theirs < mine and other_price > price:
            raise ValidationFailed(f'{room["LOCATION"]} rooms of this type must not be cheaper than '
                                   f'{other["LOCATION"]} rooms (${other["PRICE_PER_NIGHT"]}).')
        if theirs > mine and other_price < price:
            raise ValidationFailed(f'{room["LOCATION"]} rooms of this type must not cost more than '
                                   f'{other["LOCATION"]} rooms (${other["PRICE_PER_NIGHT"]}).')
