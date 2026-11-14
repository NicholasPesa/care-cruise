-- Q6: Top five trips by recorded collections
-- Construct: TOP-N query (ORDER BY ... LIMIT 5)
-- Business question: Which five trips have collected the most simulated payments so far? (Recorded collections, not accounting revenue.)
SELECT t.TRIP_ID AS trip_id,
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
LIMIT 5;
