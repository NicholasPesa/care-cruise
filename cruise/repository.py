# SQL queries for trip and booking pages
from django.db import connection


def rows(sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]


def one(sql, params=()):
    found = rows(sql, params)
    return found[0] if found else None


TRIP_SELECT = """
    SELECT t.TRIP_ID AS trip_id, t.START_DATETIME AS starts, t.END_DATETIME AS ends,
           sp.PORT_NAME AS departure_port, sp.CITY AS departure_city, sp.COUNTRY AS departure_country,
           ep.PORT_NAME AS arrival_port, ep.CITY AS arrival_city, ep.COUNTRY AS arrival_country,
           GREATEST(1, DATEDIFF(t.END_DATETIME, t.START_DATETIME)) AS nights,
           (SELECT COUNT(*) FROM NTN_TRIP_PORT tp WHERE tp.TRIP_ID = t.TRIP_ID) AS stop_count,
           (SELECT COUNT(*) FROM NTN_TRIP_ROOM_RATE r WHERE r.TRIP_ID = t.TRIP_ID) AS rooms_offered,
           (SELECT COUNT(*) FROM NTN_TRIP_ROOM_RATE r WHERE r.TRIP_ID = t.TRIP_ID
              AND NOT EXISTS (SELECT 1 FROM NTN_GROUP_STATEROOM gs WHERE gs.TRIP_ID = r.TRIP_ID AND gs.STATEROOM_NUMBER = r.STATEROOM_NUMBER)) AS rooms_available,
           (SELECT MIN(r.PRICE_PER_NIGHT) FROM NTN_TRIP_ROOM_RATE r WHERE r.TRIP_ID = t.TRIP_ID) AS lowest_rate,
           t.START_DATETIME > NOW() AS bookable
    FROM NTN_TRIP AS t
    JOIN NTN_PORT AS sp ON sp.PORT_ID = t.START_PORT_ID
    JOIN NTN_PORT AS ep ON ep.PORT_ID = t.END_PORT_ID
"""


def list_trips(search="", upcoming_only=False):
    sql = TRIP_SELECT + " WHERE (sp.PORT_NAME LIKE %s OR ep.PORT_NAME LIKE %s OR sp.CITY LIKE %s OR ep.CITY LIKE %s OR sp.COUNTRY LIKE %s OR ep.COUNTRY LIKE %s)"
    params = ["%" + search + "%"] * 6
    if upcoming_only:
        sql += " AND t.START_DATETIME > NOW()"
    sql += " ORDER BY t.START_DATETIME, t.TRIP_ID LIMIT 100"
    return rows(sql, params)


def get_trip(trip_id):
    return one(TRIP_SELECT + " WHERE t.TRIP_ID = %s", [trip_id])


def itinerary(trip_id):
    return rows("""
        SELECT p.PORT_ID AS port_id, p.PORT_NAME AS port,
            p.CITY AS city, p.COUNTRY AS country,
            tp.ARRIVAL_DATETIME AS arrival,
            tp.DEPARTURE_DATETIME AS departure
        FROM NTN_TRIP_PORT tp
        JOIN NTN_PORT p ON p.PORT_ID = tp.PORT_ID
        WHERE tp.TRIP_ID = %s
        ORDER BY tp.ARRIVAL_DATETIME, tp.PORT_ID
    """, [trip_id])


def trip_restaurants(trip_id):
    return rows("""SELECT r.RESTAURANT_ID AS id, r.RESTAURANT_NAME AS name, r.OPEN_TIME AS opens, r.CLOSE_TIME AS closes,
                          r.FLOOR AS floor, r.IN_SPECIALTY_PKG AS specialty,
                          GROUP_CONCAT(m.MEAL_NAME ORDER BY m.MEAL_ID SEPARATOR ', ') AS meals
                   FROM NTN_TRIP_RESTAURANT tr JOIN NTN_RESTAURANT r ON r.RESTAURANT_ID = tr.RESTAURANT_ID
                   LEFT JOIN NTN_RESTAURANT_MEAL rm ON rm.RESTAURANT_ID = r.RESTAURANT_ID
                   LEFT JOIN NTN_MEAL m ON m.MEAL_ID = rm.MEAL_ID
                   WHERE tr.TRIP_ID = %s GROUP BY r.RESTAURANT_ID, r.RESTAURANT_NAME, r.OPEN_TIME, r.CLOSE_TIME, r.FLOOR, r.IN_SPECIALTY_PKG
                   ORDER BY r.FLOOR, r.RESTAURANT_NAME""", [trip_id])


def trip_activities(trip_id):
    return rows("""SELECT a.ACTIVITY_ID AS id, a.ACTIVITY_NAME AS name, a.MIN_AGE AS min_age,
                          GROUP_CONCAT(u.FLOOR ORDER BY u.FLOOR SEPARATOR ', ') AS floors, COUNT(u.UNIT_ID) AS units
                   FROM NTN_TRIP_ACTIVITY ta JOIN NTN_ACTIVITY a ON a.ACTIVITY_ID = ta.ACTIVITY_ID
                   LEFT JOIN NTN_ACTIVITY_UNIT u ON u.ACTIVITY_ID = a.ACTIVITY_ID
                   WHERE ta.TRIP_ID = %s GROUP BY a.ACTIVITY_ID, a.ACTIVITY_NAME, a.MIN_AGE ORDER BY a.ACTIVITY_NAME""", [trip_id])


def trip_rooms(trip_id):
    """Every room offered on the trip with its rate and whether it is still free."""
    return rows("""SELECT r.STATEROOM_NUMBER AS number, r.PRICE_PER_NIGHT AS rate, s.LOCATION AS location,
                          st.TYPE_NAME AS type_name, st.SIZE_SQFT AS sqft, st.NUM_BEDS AS beds, st.NUM_BATHROOMS AS bathrooms,
                          st.NUM_BALCONIES AS balconies, gs.GROUP_NUMBER IS NULL AS available
                   FROM NTN_TRIP_ROOM_RATE r
                   JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = r.STATEROOM_NUMBER
                   JOIN NTN_STATEROOM_TYPE st ON st.STATEROOM_TYPE_ID = s.STATEROOM_TYPE_ID
                   LEFT JOIN NTN_GROUP_STATEROOM gs ON gs.TRIP_ID = r.TRIP_ID AND gs.STATEROOM_NUMBER = r.STATEROOM_NUMBER
                   WHERE r.TRIP_ID = %s ORDER BY st.NUM_BEDS DESC, r.PRICE_PER_NIGHT, r.STATEROOM_NUMBER""", [trip_id])


def packages():
    return rows("""SELECT PACKAGE_ID AS id, PACKAGE_NAME AS name, PACKAGE_PRICE AS price, PRICE_BASIS AS basis, MIN_AGE AS min_age
                   FROM NTN_PACKAGE ORDER BY PACKAGE_ID""")


def stateroom_types():
    return rows("""SELECT st.STATEROOM_TYPE_ID AS id, st.TYPE_NAME AS name, st.SIZE_SQFT AS sqft, st.NUM_BEDS AS beds,
                          st.NUM_BATHROOMS AS bathrooms, st.NUM_BALCONIES AS balconies, COUNT(s.STATEROOM_NUMBER) AS rooms
                   FROM NTN_STATEROOM_TYPE st LEFT JOIN NTN_STATEROOM s ON s.STATEROOM_TYPE_ID = st.STATEROOM_TYPE_ID
                   GROUP BY st.STATEROOM_TYPE_ID, st.TYPE_NAME, st.SIZE_SQFT, st.NUM_BEDS, st.NUM_BATHROOMS, st.NUM_BALCONIES
                   ORDER BY st.SIZE_SQFT DESC""")


BOOKING_SELECT = """
    SELECT g.TRIP_ID AS trip_id, g.GROUP_NUMBER AS group_number, g.GROUP_TYPE AS group_type, g.OWNER_USER_ID AS owner_id,
           g.CREATED_AT AS created_at, u.email AS owner_email,
           t.START_DATETIME AS starts, t.END_DATETIME AS ends, sp.PORT_NAME AS departure_port, ep.PORT_NAME AS arrival_port,
           (SELECT COUNT(*) FROM NTN_PASSENGER p WHERE p.TRIP_ID = g.TRIP_ID AND p.GROUP_NUMBER = g.GROUP_NUMBER) AS passengers,
           (SELECT COUNT(*) FROM NTN_GROUP_STATEROOM gs WHERE gs.TRIP_ID = g.TRIP_ID AND gs.GROUP_NUMBER = g.GROUP_NUMBER) AS rooms,
           (SELECT COALESCE(SUM(py.PAYMENT_AMOUNT),0) FROM NTN_PAYMENT py WHERE py.TRIP_ID = g.TRIP_ID AND py.GROUP_NUMBER = g.GROUP_NUMBER) AS paid
    FROM NTN_GROUP g
    JOIN NTN_TRIP t ON t.TRIP_ID = g.TRIP_ID
    JOIN NTN_PORT sp ON sp.PORT_ID = t.START_PORT_ID
    JOIN NTN_PORT ep ON ep.PORT_ID = t.END_PORT_ID
    LEFT JOIN accounts_user u ON u.id = g.OWNER_USER_ID
"""


def my_bookings(user_id):
    return rows(BOOKING_SELECT + " WHERE g.OWNER_USER_ID = %s ORDER BY t.START_DATETIME DESC, g.GROUP_NUMBER", [user_id])


def search_bookings(trip_id=None, group_number=None, name="", limit=200):
    sql = BOOKING_SELECT + " WHERE 1=1"
    params = []
    if trip_id:
        sql += " AND g.TRIP_ID = %s"
        params.append(trip_id)

    if group_number:
        sql += " AND g.GROUP_NUMBER = %s"
        params.append(group_number)

    if name:
        sql += """ AND EXISTS (SELECT 1 FROM NTN_PASSENGER p WHERE p.TRIP_ID = g.TRIP_ID AND p.GROUP_NUMBER = g.GROUP_NUMBER
                               AND (p.FIRST_NAME LIKE %s OR p.LAST_NAME LIKE %s OR p.EMAIL LIKE %s))"""
        params += ["%" + name + "%"] * 3
    sql += " ORDER BY t.START_DATETIME DESC, g.TRIP_ID, g.GROUP_NUMBER LIMIT %s"
    params.append(limit)
    return rows(sql, params)


def get_group(trip_id, group_number):
    return one(BOOKING_SELECT + " WHERE g.TRIP_ID = %s AND g.GROUP_NUMBER = %s", [trip_id, group_number])


def group_passengers(trip_id, group_number):
    return rows("""SELECT p.PASSENGER_ID AS id, p.FIRST_NAME AS first_name, p.LAST_NAME AS last_name, p.BIRTH_DATE AS birth_date,
                          p.GENDER AS gender, p.NATIONALITY AS nationality, p.EMAIL AS email, p.PHONE AS phone, p.STREET AS street,
                          p.CITY AS city, p.STATE AS state, p.POSTAL_CODE AS postal_code, p.COUNTRY AS country,
                          p.STATEROOM_NUMBER AS stateroom_number,
                          GROUP_CONCAT(pk.PACKAGE_NAME ORDER BY pk.PACKAGE_ID SEPARATOR ', ') AS package_names
                   FROM NTN_PASSENGER p
                   LEFT JOIN NTN_PASSENGER_PACKAGE pp ON pp.PASSENGER_ID = p.PASSENGER_ID
                   LEFT JOIN NTN_PACKAGE pk ON pk.PACKAGE_ID = pp.PACKAGE_ID
                   WHERE p.TRIP_ID = %s AND p.GROUP_NUMBER = %s
                   GROUP BY p.PASSENGER_ID ORDER BY p.PASSENGER_ID""", [trip_id, group_number])


def get_passenger(trip_id, group_number, passenger_id):
    return one("""SELECT PASSENGER_ID AS id, FIRST_NAME AS first_name, LAST_NAME AS last_name, BIRTH_DATE AS birth_date,
                         GENDER AS gender, NATIONALITY AS nationality, EMAIL AS email, PHONE AS phone, STREET AS street,
                         CITY AS city, STATE AS state, POSTAL_CODE AS postal_code, COUNTRY AS country, STATEROOM_NUMBER AS stateroom_number
                  FROM NTN_PASSENGER WHERE TRIP_ID = %s AND GROUP_NUMBER = %s AND PASSENGER_ID = %s""", [trip_id, group_number, passenger_id])


def group_rooms(trip_id, group_number):
    return rows("""SELECT gs.STATEROOM_NUMBER AS number, gs.PRICE_PER_NIGHT AS rate, s.LOCATION AS location, st.TYPE_NAME AS type_name,
                          st.NUM_BEDS AS beds,
                          (SELECT COUNT(*) FROM NTN_PASSENGER p WHERE p.TRIP_ID = gs.TRIP_ID AND p.GROUP_NUMBER = gs.GROUP_NUMBER
                             AND p.STATEROOM_NUMBER = gs.STATEROOM_NUMBER) AS occupants
                   FROM NTN_GROUP_STATEROOM gs
                   JOIN NTN_STATEROOM s ON s.STATEROOM_NUMBER = gs.STATEROOM_NUMBER
                   JOIN NTN_STATEROOM_TYPE st ON st.STATEROOM_TYPE_ID = s.STATEROOM_TYPE_ID
                   WHERE gs.TRIP_ID = %s AND gs.GROUP_NUMBER = %s ORDER BY gs.STATEROOM_NUMBER""", [trip_id, group_number])


def group_payments(trip_id, group_number):
    return rows("""SELECT py.PAYMENT_ID AS id, py.PAYMENT_DATE AS paid_on, py.PAYMENT_AMOUNT AS amount, py.PAYMENT_METHOD AS method,
                          py.REQUEST_ID AS request_id, u.email AS recorded_by
                   FROM NTN_PAYMENT py LEFT JOIN accounts_user u ON u.id = py.RECORDED_BY_USER_ID
                   WHERE py.TRIP_ID = %s AND py.GROUP_NUMBER = %s ORDER BY py.PAYMENT_DATE, py.PAYMENT_ID""", [trip_id, group_number])


def payment_ledger(limit=300):
    return rows("""SELECT py.PAYMENT_ID AS id, py.PAYMENT_DATE AS paid_on, py.PAYMENT_AMOUNT AS amount, py.PAYMENT_METHOD AS method,
                          py.TRIP_ID AS trip_id, py.GROUP_NUMBER AS group_number, u.email AS recorded_by
                   FROM NTN_PAYMENT py LEFT JOIN accounts_user u ON u.id = py.RECORDED_BY_USER_ID
                   ORDER BY py.PAYMENT_DATE DESC, py.PAYMENT_ID DESC LIMIT %s""", [limit])


def table_counts():
    names = ["NTN_ACTIVITY", "NTN_ACTIVITY_UNIT", "NTN_GROUP", "NTN_GROUP_STATEROOM", "NTN_MEAL", "NTN_PACKAGE", "NTN_PASSENGER",
             "NTN_PASSENGER_PACKAGE", "NTN_PAYMENT", "NTN_PORT", "NTN_RESTAURANT", "NTN_RESTAURANT_MEAL", "NTN_STATEROOM",
             "NTN_STATEROOM_TYPE", "NTN_TRIP", "NTN_TRIP_ACTIVITY", "NTN_TRIP_PORT", "NTN_TRIP_RESTAURANT",
             "NTN_TRIP_ROOM_RATE", "NTN_REQUEST_LOG", "NTN_APP_LOCK", "NTN_ID_SEQUENCE", "accounts_user", "accounts_employeeapplication"]
    out = []
    with connection.cursor() as cursor:
        for name in names:   # constant identifiers from this module, never user input
            cursor.execute("SELECT COUNT(*) FROM `" + name + "`")
            out.append({"table": name, "count": cursor.fetchone()[0]})
    return out


def passenger_history(trip_id, group_number):

    with connection.cursor() as cursor:
        cursor.callproc("NTN_GET_PASSENGER_HISTORY", [trip_id, group_number])
        names = [column[0].lower() for column in cursor.description]
        history = [dict(zip(names, row)) for row in cursor.fetchall()]
        while cursor.nextset():   # MySQL sends one extra (empty) result after CALL; read it so the next query works
            pass
    return history
