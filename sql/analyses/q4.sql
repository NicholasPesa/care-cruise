-- Q4: Ports in the network
-- Construct: SET operator (UNION removes duplicate ports across the three roles)
-- Business question: Which distinct ports does CARE use as a departure port, an arrival port or an itinerary stop, and in which role?
SELECT p.PORT_ID AS port_id, p.PORT_NAME AS port_name, UPPER(p.COUNTRY) AS country, 'Departure' AS port_role
FROM NTN_PORT AS p JOIN NTN_TRIP AS t ON t.START_PORT_ID = p.PORT_ID
UNION
SELECT p.PORT_ID, p.PORT_NAME, UPPER(p.COUNTRY), 'Arrival'
FROM NTN_PORT AS p JOIN NTN_TRIP AS t ON t.END_PORT_ID = p.PORT_ID
UNION
SELECT p.PORT_ID, p.PORT_NAME, UPPER(p.COUNTRY), 'Stop'
FROM NTN_PORT AS p JOIN NTN_TRIP_PORT AS tp ON tp.PORT_ID = p.PORT_ID
ORDER BY country, port_name, port_role;
