-- Q5: Package uptake per trip
-- Construct: WITH clause (CTE) aggregating buyers before the join so nobody is double counted
-- Business question: What share of passengers on each trip bought at least one package, and how much package revenue did the trip generate?
WITH package_buyers AS (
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
ORDER BY uptake_percent DESC, package_revenue_usd DESC, t.TRIP_ID;
