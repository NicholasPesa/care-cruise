-- Q3: Package upsell targets
-- Construct: Correlated subquery (NOT EXISTS referencing the outer passenger)
-- Business question: Which adult passengers (age 18+ at departure) have not bought any package, so the sales team can offer one before sailing?
SELECT p.TRIP_ID AS trip_id,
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
ORDER BY p.TRIP_ID, p.GROUP_NUMBER, p.LAST_NAME, p.FIRST_NAME;
