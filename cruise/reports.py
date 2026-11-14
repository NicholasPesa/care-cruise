"""The six required business analyses. Each entry is real SQL executed against NTN_CARE_PART2."""
from django.db import connection

REPORTS = {
    "q1": {
        "title": "Trip demand by route",
        "construct": "Join of at least three tables",
        "question": "For every trip, which ports does it sail between, how many nights is it, and how many groups, passengers and booked staterooms does it have?",
        "sql": """SELECT t.TRIP_ID AS trip_id,
       sp.PORT_NAME AS departure_port,
       ep.PORT_NAME AS arrival_port,
       DATE_FORMAT(t.START_DATETIME, '%Y-%m-%d %H:%i') AS departs,
       GREATEST(1, DATEDIFF(t.END_DATETIME, t.START_DATETIME)) AS nights,
       COUNT(DISTINCT g.GROUP_NUMBER) AS booked_groups,
       COUNT(DISTINCT p.PASSENGER_ID) AS passengers,
       COUNT(DISTINCT gs.STATEROOM_NUMBER) AS booked_rooms
FROM NTN_TRIP AS t
JOIN NTN_PORT AS sp ON sp.PORT_ID = t.START_PORT_ID
JOIN NTN_PORT AS ep ON ep.PORT_ID = t.END_PORT_ID
LEFT JOIN NTN_GROUP AS g ON g.TRIP_ID = t.TRIP_ID
LEFT JOIN NTN_PASSENGER AS p ON p.TRIP_ID = g.TRIP_ID AND p.GROUP_NUMBER = g.GROUP_NUMBER
LEFT JOIN NTN_GROUP_STATEROOM AS gs ON gs.TRIP_ID = g.TRIP_ID AND gs.GROUP_NUMBER = g.GROUP_NUMBER
GROUP BY t.TRIP_ID, sp.PORT_NAME, ep.PORT_NAME, t.START_DATETIME, t.END_DATETIME
ORDER BY t.START_DATETIME, t.TRIP_ID""",
    },
    "q2": {
        "title": "Large groups",
        "construct": "Multi-row subquery (tuple IN preserving the composite group key)",
        "question": "Which groups travel with at least three passengers, and on which trip?",
        "sql": """SELECT g.TRIP_ID AS trip_id,
       g.GROUP_NUMBER AS group_number,
       g.GROUP_TYPE AS group_type,
       (SELECT COUNT(*) FROM NTN_PASSENGER p WHERE p.TRIP_ID = g.TRIP_ID AND p.GROUP_NUMBER = g.GROUP_NUMBER) AS passenger_count
FROM NTN_GROUP AS g
WHERE (g.GROUP_NUMBER, g.TRIP_ID) IN (
    SELECT p.GROUP_NUMBER, p.TRIP_ID
    FROM NTN_PASSENGER AS p
    GROUP BY p.GROUP_NUMBER, p.TRIP_ID
    HAVING COUNT(*) >= 3
)
ORDER BY passenger_count DESC, g.TRIP_ID, g.GROUP_NUMBER""",
    },
    "q3": {
        "title": "Package upsell targets",
        "construct": "Correlated subquery (NOT EXISTS referencing the outer passenger)",
        "question": "Which adult passengers (age 18+ at departure) have not bought any package, so the sales team can offer one before sailing?",
        "sql": """SELECT p.TRIP_ID AS trip_id,
       p.GROUP_NUMBER AS group_number,
       p.PASSENGER_ID AS passenger_id,
       CONCAT(p.FIRST_NAME, ' ', p.LAST_NAME) AS passenger_name,
       TIMESTAMPDIFF(YEAR, p.BIRTH_DATE, t.START_DATETIME) AS age_at_departure,
       COALESCE(p.EMAIL, '(no email)') AS email
FROM NTN_PASSENGER AS p
JOIN NTN_TRIP AS t ON t.TRIP_ID = p.TRIP_ID
WHERE TIMESTAMPDIFF(YEAR, p.BIRTH_DATE, t.START_DATETIME) >= 18
  AND NOT EXISTS (
      SELECT 1 FROM NTN_PASSENGER_PACKAGE AS pp
      WHERE pp.PASSENGER_ID = p.PASSENGER_ID
  )
ORDER BY p.TRIP_ID, p.GROUP_NUMBER, p.LAST_NAME, p.FIRST_NAME""",
    },
    "q4": {
        "title": "Ports in the network",
        "construct": "SET operator (UNION removes duplicate ports across the three roles)",
        "question": "Which distinct ports does CARE use as a departure port, an arrival port or an itinerary stop, and in which role?",
        "sql": """SELECT p.PORT_ID AS port_id, p.PORT_NAME AS port_name, UPPER(p.COUNTRY) AS country, 'Departure' AS port_role
FROM NTN_PORT AS p JOIN NTN_TRIP AS t ON t.START_PORT_ID = p.PORT_ID
UNION
SELECT p.PORT_ID, p.PORT_NAME, UPPER(p.COUNTRY), 'Arrival'
FROM NTN_PORT AS p JOIN NTN_TRIP AS t ON t.END_PORT_ID = p.PORT_ID
UNION
SELECT p.PORT_ID, p.PORT_NAME, UPPER(p.COUNTRY), 'Stop'
FROM NTN_PORT AS p JOIN NTN_TRIP_PORT AS tp ON tp.PORT_ID = p.PORT_ID
ORDER BY country, port_name, port_role""",
    },
    "q5": {
        "title": "Package uptake per trip",
        "construct": "WITH clause (CTE) aggregating buyers before the join so nobody is double counted",
        "question": "What share of passengers on each trip bought at least one package, and how much package revenue did the trip generate?",
        "sql": """WITH package_buyers AS (
    SELECT pp.PASSENGER_ID,
           SUM(CASE WHEN COALESCE(pp.PRICE_BASIS_AT_PURCHASE, pk.PRICE_BASIS) = 'PER_NIGHT'
                    THEN COALESCE(pp.UNIT_PRICE_AT_PURCHASE, pk.PACKAGE_PRICE) * GREATEST(1, DATEDIFF(t.END_DATETIME, t.START_DATETIME))
                    ELSE COALESCE(pp.UNIT_PRICE_AT_PURCHASE, pk.PACKAGE_PRICE) END) AS package_spend
    FROM NTN_PASSENGER_PACKAGE pp
    JOIN NTN_PACKAGE pk ON pk.PACKAGE_ID = pp.PACKAGE_ID
    JOIN NTN_PASSENGER p ON p.PASSENGER_ID = pp.PASSENGER_ID
    JOIN NTN_TRIP t ON t.TRIP_ID = p.TRIP_ID
    GROUP BY pp.PASSENGER_ID
)
SELECT t.TRIP_ID AS trip_id,
       DATE_FORMAT(t.START_DATETIME, '%Y-%m-%d') AS departure_date,
       COUNT(p.PASSENGER_ID) AS passengers,
       COUNT(pb.PASSENGER_ID) AS package_buyers,
       ROUND(100.0 * COUNT(pb.PASSENGER_ID) / NULLIF(COUNT(p.PASSENGER_ID), 0), 1) AS uptake_percent,
       ROUND(COALESCE(SUM(pb.package_spend), 0), 2) AS package_revenue_usd
FROM NTN_TRIP AS t
LEFT JOIN NTN_PASSENGER AS p ON p.TRIP_ID = t.TRIP_ID
LEFT JOIN package_buyers AS pb ON pb.PASSENGER_ID = p.PASSENGER_ID
GROUP BY t.TRIP_ID, t.START_DATETIME
HAVING COUNT(p.PASSENGER_ID) > 0
ORDER BY uptake_percent DESC, package_revenue_usd DESC, t.TRIP_ID""",
    },
    "q6": {
        "title": "Top five trips by recorded collections",
        "construct": "TOP-N query (ORDER BY ... LIMIT 5)",
        "question": "Which five trips have collected the most simulated payments so far? (Recorded collections, not accounting revenue.)",
        "sql": """SELECT t.TRIP_ID AS trip_id,
       DATE_FORMAT(t.START_DATETIME, '%Y-%m-%d') AS departure_date,
       sp.PORT_NAME AS departure_port,
       ROUND(COALESCE(SUM(pay.PAYMENT_AMOUNT), 0), 2) AS collected_usd,
       COUNT(pay.PAYMENT_ID) AS payment_count,
       ROUND(COALESCE(AVG(pay.PAYMENT_AMOUNT), 0), 2) AS average_payment_usd
FROM NTN_TRIP AS t
JOIN NTN_PORT AS sp ON sp.PORT_ID = t.START_PORT_ID
LEFT JOIN NTN_PAYMENT AS pay ON pay.TRIP_ID = t.TRIP_ID
GROUP BY t.TRIP_ID, t.START_DATETIME, sp.PORT_NAME
ORDER BY collected_usd DESC, payment_count DESC, t.TRIP_ID
LIMIT 5""",
    },
}


def run(key):
    report = REPORTS[key]
    with connection.cursor() as cursor:
        cursor.execute(report["sql"])      # constant SQL, no user parameters
        columns = [c[0] for c in cursor.description]
        data = cursor.fetchall()
    return {"key": key, **report, "columns": columns, "rows": data}
