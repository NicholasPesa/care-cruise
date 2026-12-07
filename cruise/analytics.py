# Queries for the Dashboard page 
from django.db import connection

# run the query and return the result as a list of dicts -> better to transfer to json
# [
#     {"package": "Wi-Fi", "sold": 20},
#     {"package": "Beverage", "sold": 15}
# ]
def fetch_all(sql):
    with connection.cursor() as cursor:
        cursor.execute(sql)
        names = [column[0].lower() for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]


# numbers for the 4 cards
# using COUNT(DISTINCT) 
SUMMARY_SQL = """
SELECT 
    (SELECT COALESCE(SUM(PAYMENT_AMOUNT), 0) FROM NTN_PAYMENT) AS total_revenue,
    (SELECT COUNT(*) FROM NTN_GROUP) AS total_bookings,
    (SELECT COUNT(*) FROM NTN_PASSENGER) AS total_passengers,
    (SELECT COUNT(DISTINCT pp.PASSENGER_ID)
    FROM NTN_PASSENGER_PACKAGE AS pp
    JOIN NTN_PASSENGER AS p ON p.PASSENGER_ID = pp.PASSENGER_ID) AS package_buyers
"""

# how many passengers bought each package 
PACKAGES_SQL = """
SELECT pk.PACKAGE_NAME AS package, COUNT(pp.PASSENGER_ID) AS sold
FROM NTN_PACKAGE AS pk
LEFT JOIN NTN_PASSENGER_PACKAGE AS pp ON pp.PACKAGE_ID = pk.PACKAGE_ID
GROUP BY pk.PACKAGE_ID, pk.PACKAGE_NAME
ORDER BY sold DESC, pk.PACKAGE_NAME
"""

# payments by the port where the trip ends
REVENUE_BY_DESTINATION_SQL = """
SELECT ep.PORT_NAME AS destination, COALESCE(SUM(pay.PAYMENT_AMOUNT), 0) AS revenue
FROM NTN_TRIP AS t
JOIN NTN_PORT AS ep ON ep.PORT_ID = t.END_PORT_ID
LEFT JOIN NTN_PAYMENT AS pay ON pay.TRIP_ID = t.TRIP_ID
GROUP BY ep.PORT_ID, ep.PORT_NAME
ORDER BY revenue DESC, ep.PORT_NAME
"""

# payments by the month they were paid
MONTHLY_REVENUE_SQL = """
SELECT DATE_FORMAT(PAYMENT_DATE, '%Y-%m') AS month, SUM(PAYMENT_AMOUNT) AS revenue
FROM NTN_PAYMENT
GROUP BY month
ORDER BY month
"""

# bookings by the month the trip leaves 
BOOKINGS_BY_MONTH_SQL = """
SELECT DATE_FORMAT(t.START_DATETIME, '%Y-%m') AS month, COUNT(g.GROUP_NUMBER) AS bookings
FROM NTN_TRIP AS t
LEFT JOIN NTN_GROUP AS g ON g.TRIP_ID = t.TRIP_ID
GROUP BY month
ORDER BY month
"""


def fill_missing_months(rows, value_key):
    # GROUP BY month skips months with no data, so a line chart would jump straight
    # from e.g. July to September. Add the missing months with a value of 0.
    if not rows:
        return rows
    values = {row["month"]: row[value_key] for row in rows}
    year, month = map(int, rows[0]["month"].split("-"))
    last = rows[-1]["month"]
    result = []
    while True:
        key = f"{year:04d}-{month:02d}"
        result.append({"month": key, value_key: values.get(key, 0)})
        if key == last:
            break
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return result


def dashboard():
    summary = fetch_all(SUMMARY_SQL)[0]

    # calculate package adoption rate
    total = summary["total_passengers"]
    buyers = summary["package_buyers"]
    # Avoid dividing by zero when there are no passengers
    if total > 0:
        summary["package_adoption_percent"] = round(buyers / total * 100, 1)
    else:
        summary["package_adoption_percent"] = 0
    # Combine all dashboard data so the frontend only needs one API call
    result = {}
    result["summary"] = summary
    result["packages"] = fetch_all(PACKAGES_SQL)
    result["revenue_by_destination"] = fetch_all(REVENUE_BY_DESTINATION_SQL)
    result["monthly_revenue"] = fill_missing_months(fetch_all(MONTHLY_REVENUE_SQL), "revenue")
    result["bookings_by_month"] = fill_missing_months(fetch_all(BOOKINGS_BY_MONTH_SQL), "bookings")
    return result