-- Q2: Large groups
-- Construct: Multi-row subquery (tuple IN preserving the composite group key)
-- Business question: Which groups travel with at least three passengers, and on which trip?
SELECT g.TRIP_ID AS trip_id,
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
ORDER BY passenger_count DESC, g.TRIP_ID, g.GROUP_NUMBER;
