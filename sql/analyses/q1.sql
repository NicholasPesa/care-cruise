-- Q1: Trip demand by route
-- Construct: Join of at least three tables
-- Business question: For every trip, which ports does it sail between, how many nights is it, and how many groups, passengers and booked staterooms does it have?
SELECT t.TRIP_ID AS trip_id,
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
ORDER BY t.START_DATETIME, t.TRIP_ID;
