"""Business services for the submitted NTN cruise tables.

Every mutation here runs inside one ``transaction.atomic`` block, takes InnoDB row locks in a
single global order and is retried a bounded number of times on deadlock. HTML views and JSON
views both call these functions; authorization is enforced here as well as in the views.

Lock order (always the same, never reversed):
    NTN_APP_LOCK('SHIP_SCHEDULE')  ->  NTN_TRIP row  ->  NTN_GROUP row
    ->  NTN_GROUP_STATEROOM / NTN_PACKAGE rows in ascending key order  ->  NTN_ID_SEQUENCE row
"""
import hashlib
import json
import logging
import random
import time
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.db import OperationalError, IntegrityError, connection, transaction

log = logging.getLogger("care.services")

MYSQL_DEADLOCK = 1213
MYSQL_LOCK_WAIT_TIMEOUT = 1205
MYSQL_DUPLICATE = 1062


class ServiceError(Exception):
    """Base class; ``message`` is safe to show to the user."""
    status = 400

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class ValidationFailed(ServiceError):
    status = 400


class NotFound(ServiceError):
    status = 404


class Forbidden(ServiceError):
    status = 403


class Conflict(ServiceError):
    status = 409


class Retryable(ServiceError):
    """Deadlock/lock-wait retries exhausted; the client may safely resubmit the same request."""
    status = 503


# --------------------------------------------------------------------------- SQL helpers

def fetch_all(cursor, sql, params=()):
    cursor.execute(sql, params)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, r)) for r in cursor.fetchall()]


def fetch_one(cursor, sql, params=()):
    found = fetch_all(cursor, sql, params)
    return found[0] if found else None


def run_with_retry(work, attempts=None):
    """Run ``work(cursor)`` inside atomic(); retry whole transaction on 1213/1205."""
    attempts = attempts or settings.CARE_DEADLOCK_ATTEMPTS
    for attempt in range(1, attempts + 1):
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    return work(cursor)
        except OperationalError as exc:  # raised after atomic() rolled the attempt back
            code = exc.args[0] if exc.args else None
            if code not in (MYSQL_DEADLOCK, MYSQL_LOCK_WAIT_TIMEOUT) or attempt == attempts:
                if code in (MYSQL_DEADLOCK, MYSQL_LOCK_WAIT_TIMEOUT):
                    log.warning("transaction gave up after %s attempts (mysql %s)", attempt, code)
                    raise Retryable("The booking system was busy. Nothing was saved; please retry.") from exc
                raise
            log.warning("mysql %s on attempt %s; retrying", code, attempt)
            time.sleep(random.uniform(0.02, 0.15) * attempt)


def payload_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


# --------------------------------------------------------------------------- locks and ids

def lock_schedule(cursor):
    cursor.execute("SELECT LOCK_NAME FROM NTN_APP_LOCK WHERE LOCK_NAME='SHIP_SCHEDULE' FOR UPDATE")


def lock_trip(cursor, trip_id):
    trip = fetch_one(cursor, """SELECT TRIP_ID, START_DATETIME, END_DATETIME, START_PORT_ID, END_PORT_ID
                                FROM NTN_TRIP WHERE TRIP_ID=%s FOR UPDATE""", [trip_id])
    if trip is None:
        raise NotFound("Trip not found.")
    return trip


def lock_group(cursor, trip_id, group_number):
    group = fetch_one(cursor, """SELECT GROUP_NUMBER, TRIP_ID, GROUP_TYPE, OWNER_USER_ID, BOOKING_REQUEST_ID
                                 FROM NTN_GROUP WHERE TRIP_ID=%s AND GROUP_NUMBER=%s FOR UPDATE""",
                      [trip_id, group_number])
    if group is None:
        raise NotFound("Booking not found.")
    return group


def next_ids(cursor, seq_name, count=1):
    """Reserve ``count`` consecutive identifiers under the sequence row lock."""
    cursor.execute("SELECT NEXT_VALUE FROM NTN_ID_SEQUENCE WHERE SEQ_NAME=%s FOR UPDATE", [seq_name])
    row = cursor.fetchone()
    if row is None:
        raise ValidationFailed(f"Identifier sequence {seq_name} is missing.")
    start = int(row[0])
    cursor.execute("UPDATE NTN_ID_SEQUENCE SET NEXT_VALUE=%s WHERE SEQ_NAME=%s", [start + count, seq_name])
    return list(range(start, start + count))


def next_group_number(cursor, trip_id):
    # Safe only because the caller already holds the NTN_TRIP row lock for this trip.
    cursor.execute("SELECT COALESCE(MAX(GROUP_NUMBER), 0) + 1 FROM NTN_GROUP WHERE TRIP_ID=%s", [trip_id])
    number = int(cursor.fetchone()[0])
    if number > 9999:
        raise ValidationFailed("This trip has no group numbers left.")
    return number


# --------------------------------------------------------------------------- idempotency

def check_request(cursor, user_id, operation, request_id, payload):
    """Return a previous result reference for an exact replay, raise on misuse, else None."""
    if not request_id:
        raise ValidationFailed("Missing request identifier; reload the form and try again.")
    cursor.execute("""SELECT PAYLOAD_HASH, OUTCOME, RESULT_REF FROM NTN_REQUEST_LOG
                      WHERE USER_ID=%s AND OPERATION=%s AND REQUEST_ID=%s FOR UPDATE""",
                   [user_id, operation, request_id])
    row = cursor.fetchone()
    if row is None:
        return None
    stored_hash, outcome, result_ref = row
    if stored_hash != payload_hash(payload):
        raise Conflict("This request identifier was already used with different data. Reload the form.")
    if outcome == "DELETED":
        raise Conflict("This request already completed and its booking was later deleted.")
    return result_ref


def record_request(cursor, user_id, operation, request_id, payload, result_ref):
    cursor.execute("""INSERT INTO NTN_REQUEST_LOG (USER_ID, OPERATION, REQUEST_ID, PAYLOAD_HASH, OUTCOME, RESULT_REF, CREATED_AT)
                      VALUES (%s,%s,%s,%s,'COMPLETED',%s,%s)""",
                   [user_id, operation, request_id, payload_hash(payload), result_ref, datetime.now()])


# --------------------------------------------------------------------------- business rules

def trip_nights(trip):
    """Calendar-date difference between departure and arrival, minimum one night (documented assumption)."""
    start, end = trip["START_DATETIME"], trip["END_DATETIME"]
    return max(1, (end.date() - start.date()).days)


def age_on(birth_date, when):
    when = when.date() if isinstance(when, datetime) else when
    years = when.year - birth_date.year
    if (when.month, when.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


def pays_fare(age):
    return age >= settings.CARE_FARE_MIN_AGE


def uses_bed(age):
    return age >= settings.CARE_BED_MIN_AGE


def validate_passenger(p, trip):
    """Server-side validation shared by booking creation and passenger edits."""
    errors = []
    bd = p.get("birth_date")
    if not isinstance(bd, date):
        errors.append("Birth date is required.")
    else:
        departure = trip["START_DATETIME"].date()
        if bd > date.today():
            errors.append("Birth date cannot be in the future.")
        elif bd > departure:
            errors.append("Passenger must be born before the trip departs.")
        elif age_on(bd, departure) > 120:
            errors.append("Birth date is not plausible.")
    for name, limit in (("first_name", 30), ("last_name", 30), ("nationality", 30), ("street", 50), ("city", 30), ("country", 30)):
        value = (p.get(name) or "").strip()
        if not value:
            errors.append(f"{name.replace('_', ' ').capitalize()} is required.")
        elif len(value) > limit:
            errors.append(f"{name.replace('_', ' ').capitalize()} is too long.")
    if p.get("gender") not in ("Male", "Female", "Unknown"):
        errors.append("Gender must be Male, Female or Unknown.")
    email = (p.get("email") or "").strip()
    if email and ("@" not in email or "." not in email.split("@")[-1] or len(email) > 50):
        errors.append("Email address is not valid.")
    if errors:
        raise ValidationFailed(" ".join(errors))


def _group_rooms(cursor, trip_id, group_number, lock=False):
    return fetch_all(cursor, f"""
        SELECT gs.STATEROOM_NUMBER, gs.PRICE_PER_NIGHT, st.NUM_BEDS, st.TYPE_NAME, s.LOCATION
        FROM NTN_GROUP_STATEROOM gs
        JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = gs.STATEROOM_NUMBER
        JOIN NTN_STATEROOM_TYPE st ON st.STATEROOM_TYPE_ID = s.STATEROOM_TYPE_ID
        WHERE gs.TRIP_ID=%s AND gs.GROUP_NUMBER=%s ORDER BY gs.STATEROOM_NUMBER{' FOR UPDATE' if lock else ''}""",
        [trip_id, group_number])


def _group_passengers(cursor, trip_id, group_number):
    return fetch_all(cursor, """SELECT PASSENGER_ID, FIRST_NAME, LAST_NAME, BIRTH_DATE, STATEROOM_NUMBER
                                FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s ORDER BY PASSENGER_ID""",
                     [trip_id, group_number])


def check_capacity(trip, rooms, passengers):
    """Every passenger sleeps in a booked room; bed-using guests never exceed the room's beds."""
    beds = {int(r["STATEROOM_NUMBER"]): int(r["NUM_BEDS"]) for r in rooms}
    used = {k: 0 for k in beds}
    for p in passengers:
        room = p.get("STATEROOM_NUMBER", p.get("stateroom_number"))
        if room is None or int(room) not in beds:
            raise ValidationFailed("Each passenger must be assigned to one of the booking's staterooms.")
        bd = p.get("BIRTH_DATE", p.get("birth_date"))
        if uses_bed(age_on(bd, trip["START_DATETIME"])):
            used[int(room)] += 1
    for room, count in used.items():
        if count > beds[room]:
            raise ValidationFailed(f"Stateroom {room} has {beds[room]} beds but {count} guests aged "
                                   f"{settings.CARE_BED_MIN_AGE}+ were assigned to it.")


def _payments_total(cursor, trip_id, group_number):
    cursor.execute("SELECT COALESCE(SUM(PAYMENT_AMOUNT),0), COUNT(*) FROM NTN_PAYMENT WHERE TRIP_ID=%s AND GROUP_NUMBER=%s",
                   [trip_id, group_number])
    total, count = cursor.fetchone()
    return Decimal(total), int(count)


def compute_bill(cursor, trip, group_number):
    """Itemised bill. Subtotals are computed separately so payments are never multiplied by rows."""
    nights = trip_nights(trip)
    rooms = {int(r["STATEROOM_NUMBER"]): r for r in _group_rooms(cursor, trip["TRIP_ID"], group_number)}
    passengers = fetch_all(cursor, """
        SELECT p.PASSENGER_ID, p.FIRST_NAME, p.LAST_NAME, p.BIRTH_DATE, p.STATEROOM_NUMBER
        FROM NTN_PASSENGER p WHERE p.TRIP_ID=%s AND p.GROUP_NUMBER=%s ORDER BY p.PASSENGER_ID""",
        [trip["TRIP_ID"], group_number])
    lines, room_total = [], Decimal("0.00")
    for p in passengers:
        age = age_on(p["BIRTH_DATE"], trip["START_DATETIME"])
        room = rooms.get(int(p["STATEROOM_NUMBER"])) if p["STATEROOM_NUMBER"] is not None else None
        rate = Decimal(room["PRICE_PER_NIGHT"]) if room else Decimal("0")
        charge = (rate * nights if (room and pays_fare(age)) else Decimal("0")).quantize(Decimal("0.01"))
        room_total += charge
        lines.append({"kind": "room", "passenger_id": int(p["PASSENGER_ID"]),
                      "name": f'{p["FIRST_NAME"]} {p["LAST_NAME"]}', "age": age,
                      "room": int(p["STATEROOM_NUMBER"]) if p["STATEROOM_NUMBER"] is not None else None,
                      "rate": rate, "nights": nights, "charge": charge,
                      "note": "" if pays_fare(age) else f"free: under {settings.CARE_FARE_MIN_AGE}"})
    packages = fetch_all(cursor, """
        SELECT pp.PASSENGER_ID, pp.PACKAGE_ID, pk.PACKAGE_NAME, pp.PURCHASE_DATE,
               COALESCE(pp.UNIT_PRICE_AT_PURCHASE, pk.PACKAGE_PRICE) AS UNIT_PRICE,
               COALESCE(pp.PRICE_BASIS_AT_PURCHASE, pk.PRICE_BASIS) AS BASIS,
               p.FIRST_NAME, p.LAST_NAME
        FROM NTN_PASSENGER_PACKAGE pp
        JOIN NTN_PASSENGER p ON p.PASSENGER_ID = pp.PASSENGER_ID
        JOIN NTN_PACKAGE pk ON pk.PACKAGE_ID = pp.PACKAGE_ID
        WHERE p.TRIP_ID=%s AND p.GROUP_NUMBER=%s ORDER BY pp.PASSENGER_ID, pp.PACKAGE_ID""",
        [trip["TRIP_ID"], group_number])
    package_total = Decimal("0.00")
    for pk in packages:
        unit = Decimal(pk["UNIT_PRICE"])
        charge = (unit * nights if pk["BASIS"] == "PER_NIGHT" else unit).quantize(Decimal("0.01"))
        package_total += charge
        lines.append({"kind": "package", "passenger_id": int(pk["PASSENGER_ID"]), "package_id": int(pk["PACKAGE_ID"]),
                      "name": f'{pk["FIRST_NAME"]} {pk["LAST_NAME"]}', "package": pk["PACKAGE_NAME"],
                      "basis": pk["BASIS"], "rate": unit, "nights": nights if pk["BASIS"] == "PER_NIGHT" else 1,
                      "charge": charge, "purchase_date": pk["PURCHASE_DATE"]})
    paid, payment_count = _payments_total(cursor, trip["TRIP_ID"], group_number)
    total = room_total + package_total
    return {"nights": nights, "lines": lines, "room_total": room_total, "package_total": package_total,
            "total": total, "paid": paid, "payment_count": payment_count, "balance": total - paid,
            "fare_min_age": settings.CARE_FARE_MIN_AGE}


# --------------------------------------------------------------------------- authorization

def require_access(user, group):
    """Customers reach only groups they own; staff reach every group. Historical rows are staff-only."""
    if user.is_staff:
        return
    owner = group.get("OWNER_USER_ID")
    if owner is None or int(owner) != int(user.pk):
        raise NotFound("Booking not found.")   # 404 so other customers cannot probe group numbers


def _assert_unpaid(cursor, trip_id, group_number, what):
    paid, count = _payments_total(cursor, trip_id, group_number)
    if count:
        raise ValidationFailed(f"This booking already has recorded payments, so {what} is locked. "
                               "Contact-only details can still be corrected.")


# --------------------------------------------------------------------------- booking creation

def create_booking(user, trip_id, group_type, room_numbers, passengers, request_id):
    """Atomically create NTN_GROUP + NTN_GROUP_STATEROOM + NTN_PASSENGER rows for one trip.

    ``passengers`` is a list of dicts with keys first_name, last_name, birth_date, gender,
    nationality, email, phone, street, city, state, postal_code, country, stateroom_number.
    Returns (trip_id, group_number, replayed).
    """
    if group_type not in settings.CARE_GROUP_TYPES:
        raise ValidationFailed("Choose a valid group type.")
    room_numbers = sorted({int(r) for r in room_numbers})
    if not room_numbers:
        raise ValidationFailed("Select at least one stateroom.")
    if not passengers:
        raise ValidationFailed("Add at least one passenger.")
    if len(passengers) > settings.CARE_MAX_PASSENGERS_PER_BOOKING:
        raise ValidationFailed("Too many passengers for one booking.")
    payload = {"trip": int(trip_id), "group_type": group_type, "rooms": room_numbers, "passengers": passengers}

    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        replay = check_request(cursor, user.pk, "CREATE_BOOKING", request_id, payload)
        if replay:
            t, g = replay.split("/")
            return int(t), int(g), True
        if trip["START_DATETIME"] <= datetime.now():
            raise ValidationFailed("This trip has already departed and cannot be booked.")
        for p in passengers:
            validate_passenger(p, trip)
            if int(p.get("stateroom_number") or 0) not in room_numbers:
                raise ValidationFailed("Each passenger must be assigned to one of the selected staterooms.")
        placeholders = ",".join(["%s"] * len(room_numbers))
        rates = fetch_all(cursor, f"""
            SELECT r.STATEROOM_NUMBER, r.PRICE_PER_NIGHT, st.NUM_BEDS
            FROM NTN_TRIP_ROOM_RATE r
            JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = r.STATEROOM_NUMBER
            JOIN NTN_STATEROOM_TYPE st ON st.STATEROOM_TYPE_ID = s.STATEROOM_TYPE_ID
            WHERE r.TRIP_ID=%s AND r.STATEROOM_NUMBER IN ({placeholders}) ORDER BY r.STATEROOM_NUMBER FOR UPDATE""",
            [trip_id, *room_numbers])
        if len(rates) != len(room_numbers):
            raise ValidationFailed("One of the selected staterooms is not offered on this trip.")
        taken = fetch_all(cursor, f"""SELECT STATEROOM_NUMBER FROM NTN_GROUP_STATEROOM
                                      WHERE TRIP_ID=%s AND STATEROOM_NUMBER IN ({placeholders})
                                      ORDER BY STATEROOM_NUMBER FOR UPDATE""", [trip_id, *room_numbers])
        if taken:
            rooms = ", ".join(str(int(t["STATEROOM_NUMBER"])) for t in taken)
            raise Conflict(f"Stateroom {rooms} was just booked by another group. Choose a different room.")
        check_capacity(trip, rates, passengers)
        group_number = next_group_number(cursor, trip_id)
        cursor.execute("""INSERT INTO NTN_GROUP (GROUP_NUMBER, GROUP_TYPE, TRIP_ID, OWNER_USER_ID, BOOKING_REQUEST_ID, CREATED_AT)
                          VALUES (%s,%s,%s,%s,%s,%s)""", [group_number, group_type, trip_id, user.pk, request_id, datetime.now()])
        try:
            cursor.executemany("INSERT INTO NTN_GROUP_STATEROOM (GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER, PRICE_PER_NIGHT) VALUES (%s,%s,%s,%s)",
                               [(group_number, trip_id, int(r["STATEROOM_NUMBER"]), r["PRICE_PER_NIGHT"]) for r in rates])
        except IntegrityError as exc:   # unique (TRIP_ID, STATEROOM_NUMBER) is the final guard
            raise Conflict("A selected stateroom was booked by another group at the same time.") from exc
        ids = next_ids(cursor, "PASSENGER_ID", len(passengers))
        cursor.executemany("""INSERT INTO NTN_PASSENGER (PASSENGER_ID, FIRST_NAME, LAST_NAME, BIRTH_DATE, GENDER, NATIONALITY,
                              EMAIL, PHONE, STREET, CITY, STATE, POSTAL_CODE, COUNTRY, GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                           [_passenger_row(pid, p, group_number, trip_id) for pid, p in zip(ids, passengers)])
        record_request(cursor, user.pk, "CREATE_BOOKING", request_id, payload, f"{int(trip_id)}/{group_number}")
        return int(trip_id), group_number, False

    return run_with_retry(work)


def _passenger_row(pid, p, group_number, trip_id):
    clean = lambda k: ((p.get(k) or "").strip() or None)
    return (pid, p["first_name"].strip(), p["last_name"].strip(), p["birth_date"], p["gender"], p["nationality"].strip(),
            clean("email"), clean("phone"), p["street"].strip(), p["city"].strip(), clean("state"), clean("postal_code"),
            p["country"].strip(), group_number, trip_id, int(p["stateroom_number"]))


# --------------------------------------------------------------------------- booking changes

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
        cursor.execute("""INSERT INTO NTN_PASSENGER (PASSENGER_ID, FIRST_NAME, LAST_NAME, BIRTH_DATE, GENDER, NATIONALITY,
                          EMAIL, PHONE, STREET, CITY, STATE, POSTAL_CODE, COUNTRY, GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                       _passenger_row(pid, p, group_number, trip_id))
        return pid
    return run_with_retry(work)


def update_passenger(user, trip_id, group_number, passenger_id, p):
    """Contact details can always change; fare-relevant fields (birth date, room) only while unpaid."""
    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        current = fetch_one(cursor, "SELECT * FROM NTN_PASSENGER WHERE PASSENGER_ID=%s AND TRIP_ID=%s AND GROUP_NUMBER=%s FOR UPDATE",
                            [passenger_id, trip_id, group_number])
        if current is None:
            raise NotFound("Passenger not found.")
        validate_passenger(p, trip)
        fare_changed = (p["birth_date"] != current["BIRTH_DATE"]) or (int(p["stateroom_number"]) != int(current["STATEROOM_NUMBER"] or 0))
        if fare_changed:
            _assert_unpaid(cursor, trip_id, group_number, "changing a birth date or stateroom")
            rooms = _group_rooms(cursor, trip_id, group_number, lock=True)
            others = [x for x in _group_passengers(cursor, trip_id, group_number) if int(x["PASSENGER_ID"]) != int(passenger_id)]
            check_capacity(trip, rooms, others + [p])
        row = _passenger_row(passenger_id, p, group_number, trip_id)
        cursor.execute("""UPDATE NTN_PASSENGER SET FIRST_NAME=%s, LAST_NAME=%s, BIRTH_DATE=%s, GENDER=%s, NATIONALITY=%s,
                          EMAIL=%s, PHONE=%s, STREET=%s, CITY=%s, STATE=%s, POSTAL_CODE=%s, COUNTRY=%s, STATEROOM_NUMBER=%s
                          WHERE PASSENGER_ID=%s""", [*row[1:13], row[15], passenger_id])
        return passenger_id
    return run_with_retry(work)


def delete_passenger(user, trip_id, group_number, passenger_id):
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "removing passengers")
        existing = _group_passengers(cursor, trip_id, group_number)
        if not any(int(x["PASSENGER_ID"]) == int(passenger_id) for x in existing):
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
        rate = fetch_one(cursor, "SELECT PRICE_PER_NIGHT FROM NTN_TRIP_ROOM_RATE WHERE TRIP_ID=%s AND STATEROOM_NUMBER=%s FOR UPDATE",
                         [trip_id, stateroom_number])
        if rate is None:
            raise ValidationFailed("That stateroom is not offered on this trip.")
        if fetch_one(cursor, "SELECT 1 AS x FROM NTN_GROUP_STATEROOM WHERE TRIP_ID=%s AND STATEROOM_NUMBER=%s FOR UPDATE",
                     [trip_id, stateroom_number]):
            raise Conflict("That stateroom is already booked on this trip.")
        try:
            cursor.execute("INSERT INTO NTN_GROUP_STATEROOM (GROUP_NUMBER, TRIP_ID, STATEROOM_NUMBER, PRICE_PER_NIGHT) VALUES (%s,%s,%s,%s)",
                           [group_number, trip_id, stateroom_number, rate["PRICE_PER_NIGHT"]])
        except IntegrityError as exc:
            raise Conflict("That stateroom was booked by another group at the same time.") from exc
        return True
    return run_with_retry(work)


def remove_room(user, trip_id, group_number, stateroom_number):
    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "removing staterooms")
        rooms = _group_rooms(cursor, trip_id, group_number, lock=True)
        if not any(int(r["STATEROOM_NUMBER"]) == int(stateroom_number) for r in rooms):
            raise NotFound("That stateroom is not part of this booking.")
        if len(rooms) == 1:
            raise ValidationFailed("A booking needs at least one stateroom.")
        cursor.execute("SELECT COUNT(*) FROM NTN_PASSENGER WHERE TRIP_ID=%s AND GROUP_NUMBER=%s AND STATEROOM_NUMBER=%s",
                       [trip_id, group_number, stateroom_number])
        if cursor.fetchone()[0]:
            raise ValidationFailed("Move the passengers out of this stateroom before removing it.")
        cursor.execute("DELETE FROM NTN_GROUP_STATEROOM WHERE TRIP_ID=%s AND GROUP_NUMBER=%s AND STATEROOM_NUMBER=%s",
                       [trip_id, group_number, stateroom_number])
        return True
    return run_with_retry(work)


def purchase_package(user, trip_id, group_number, passenger_id, package_id):
    """Snapshot the package price/basis at purchase; eligibility uses age at departure."""
    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "buying packages")
        passenger = fetch_one(cursor, "SELECT PASSENGER_ID, BIRTH_DATE FROM NTN_PASSENGER WHERE PASSENGER_ID=%s AND TRIP_ID=%s AND GROUP_NUMBER=%s",
                              [passenger_id, trip_id, group_number])
        if passenger is None:
            raise NotFound("Passenger not found.")
        package = fetch_one(cursor, "SELECT PACKAGE_ID, PACKAGE_NAME, PACKAGE_PRICE, PRICE_BASIS, MIN_AGE FROM NTN_PACKAGE WHERE PACKAGE_ID=%s FOR UPDATE",
                            [package_id])
        if package is None:
            raise NotFound("Package not found.")
        age = age_on(passenger["BIRTH_DATE"], trip["START_DATETIME"])
        if age < int(package["MIN_AGE"]):
            raise ValidationFailed(f'{package["PACKAGE_NAME"]} requires age {int(package["MIN_AGE"])}+ at departure; this passenger is {age}.')
        if package["PRICE_BASIS"] not in settings.CARE_PACKAGE_BASES:
            raise ValidationFailed("This package has an unsupported price basis; ask staff to correct the catalog.")
        if fetch_one(cursor, "SELECT 1 AS x FROM NTN_PASSENGER_PACKAGE WHERE PASSENGER_ID=%s AND PACKAGE_ID=%s", [passenger_id, package_id]):
            raise ValidationFailed("This passenger already has that package.")
        cursor.execute("""INSERT INTO NTN_PASSENGER_PACKAGE (PASSENGER_ID, PACKAGE_ID, PURCHASE_DATE, UNIT_PRICE_AT_PURCHASE, PRICE_BASIS_AT_PURCHASE)
                          VALUES (%s,%s,%s,%s,%s)""", [passenger_id, package_id, date.today(), package["PACKAGE_PRICE"], package["PRICE_BASIS"]])
        return True
    return run_with_retry(work)


def remove_package(user, trip_id, group_number, passenger_id, package_id):
    def work(cursor):
        lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        _assert_unpaid(cursor, trip_id, group_number, "removing packages")
        cursor.execute("""DELETE pp FROM NTN_PASSENGER_PACKAGE pp JOIN NTN_PASSENGER p ON p.PASSENGER_ID = pp.PASSENGER_ID
                          WHERE pp.PASSENGER_ID=%s AND pp.PACKAGE_ID=%s AND p.TRIP_ID=%s AND p.GROUP_NUMBER=%s""",
                       [passenger_id, package_id, trip_id, group_number])
        if cursor.rowcount == 0:
            raise NotFound("Package purchase not found.")
        return True
    return run_with_retry(work)


def delete_booking(user, trip_id, group_number):
    """Real DELETE of an unpaid booking; leaves a tombstone in the request ledger."""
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
        if group.get("BOOKING_REQUEST_ID") and group.get("OWNER_USER_ID") is not None:
            cursor.execute("""UPDATE NTN_REQUEST_LOG SET OUTCOME='DELETED' WHERE USER_ID=%s AND OPERATION='CREATE_BOOKING' AND REQUEST_ID=%s""",
                           [int(group["OWNER_USER_ID"]), group["BOOKING_REQUEST_ID"]])
        return True
    return run_with_retry(work)


# --------------------------------------------------------------------------- payments

def record_payment(user, trip_id, group_number, amount, method, request_id, payment_date=None):
    """Append one simulated payment. Replays with the same request id return the earlier payment id."""
    try:
        amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    except Exception as exc:
        raise ValidationFailed("Enter a valid amount.") from exc
    if amount <= 0:
        raise ValidationFailed("Payment amount must be positive.")
    if method not in settings.CARE_PAYMENT_METHODS:
        raise ValidationFailed("Choose a valid payment method.")
    payment_date = payment_date or date.today()
    payload = {"trip": int(trip_id), "group": int(group_number), "amount": str(amount), "method": method, "date": str(payment_date)}

    def work(cursor):
        trip = lock_trip(cursor, trip_id)
        group = lock_group(cursor, trip_id, group_number)
        require_access(user, group)
        replay = check_request(cursor, user.pk, "RECORD_PAYMENT", request_id, payload)
        if replay:
            return int(replay), True
        bill = compute_bill(cursor, trip, group_number)
        if bill["balance"] <= 0:
            raise ValidationFailed("This booking is fully paid; no further payment is due.")
        if amount > bill["balance"]:
            raise ValidationFailed(f'Amount exceeds the outstanding balance of ${bill["balance"]:.2f}.')
        pid = next_ids(cursor, "PAYMENT_ID")[0]
        cursor.execute("""INSERT INTO NTN_PAYMENT (PAYMENT_ID, PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, GROUP_NUMBER, TRIP_ID, REQUEST_ID, RECORDED_BY_USER_ID)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", [pid, payment_date, amount, method, group_number, trip_id, request_id, user.pk])
        record_request(cursor, user.pk, "RECORD_PAYMENT", request_id, payload, str(pid))
        return pid, False

    return run_with_retry(work)


# --------------------------------------------------------------------------- staff: trips/rates

LOCATION_ORDER = ["Forward", "Aft", "Left", "Right"]


def validate_trip_window(cursor, trip_id, start, end, exclude_self):
    """Called under the SHIP_SCHEDULE lock: one ship means trips never overlap."""
    if end <= start:
        raise ValidationFailed("The trip must end after it starts.")
    if (end.date() - start.date()).days < 1:
        raise ValidationFailed("A bookable trip needs at least one night.")
    clash = fetch_one(cursor, """SELECT TRIP_ID FROM NTN_TRIP WHERE START_DATETIME < %s AND END_DATETIME > %s
                                 AND (%s = 0 OR TRIP_ID <> %s) ORDER BY TRIP_ID LIMIT 1""",
                      [end, start, 1 if exclude_self else 0, trip_id])
    if clash:
        raise ValidationFailed(f'The ship is already sailing trip {int(clash["TRIP_ID"])} during that window.')


def validate_rate_ordering(cursor, trip_id, stateroom_number, price):
    """Business case: within a type, per-night price rises Forward < Aft < Left < Right (non-decreasing)."""
    room = fetch_one(cursor, "SELECT LOCATION, STATEROOM_TYPE_ID FROM NTN_STATEROOM WHERE STATEROOM_NUMBER=%s", [stateroom_number])
    if room is None:
        raise ValidationFailed("Unknown stateroom.")
    if room["LOCATION"] not in LOCATION_ORDER:
        return
    siblings = fetch_all(cursor, """SELECT s.LOCATION, r.PRICE_PER_NIGHT FROM NTN_TRIP_ROOM_RATE r
                                    JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = r.STATEROOM_NUMBER
                                    WHERE r.TRIP_ID=%s AND s.STATEROOM_TYPE_ID=%s AND r.STATEROOM_NUMBER<>%s""",
                         [trip_id, room["STATEROOM_TYPE_ID"], stateroom_number])
    mine = LOCATION_ORDER.index(room["LOCATION"])
    for s in siblings:
        if s["LOCATION"] not in LOCATION_ORDER:
            continue
        theirs = LOCATION_ORDER.index(s["LOCATION"])
        if theirs < mine and Decimal(s["PRICE_PER_NIGHT"]) > price:
            raise ValidationFailed(f'{room["LOCATION"]} rooms of this type must not be cheaper than {s["LOCATION"]} rooms (${s["PRICE_PER_NIGHT"]}).')
        if theirs > mine and Decimal(s["PRICE_PER_NIGHT"]) < price:
            raise ValidationFailed(f'{room["LOCATION"]} rooms of this type must not cost more than {s["LOCATION"]} rooms (${s["PRICE_PER_NIGHT"]}).')
