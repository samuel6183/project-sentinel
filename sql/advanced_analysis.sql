-- Advanced analytical SQL; requires SQLite 3.25+.
-- Run after generating data/transactions.sqlite3 with sentinel.pipeline.
-- Synthetic transactions only; no real fraud or savings claims.
WITH daily AS (
 SELECT provider, substr(timestamp,1,10) AS day, COUNT(*) AS attempts,
 SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approvals
 FROM transactions GROUP BY provider, substr(timestamp,1,10)
)
SELECT provider, day, attempts, 1.0*approvals/attempts AS approval_rate,
 1.0*SUM(approvals) OVER w / SUM(attempts) OVER w AS trailing_7_observed_day_approval_rate
FROM daily
WINDOW w AS (PARTITION BY provider ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
ORDER BY provider, day;

WITH discrepancies AS (
 SELECT transaction_id, provider, timestamp,
 ABS(actual_settlement-expected_settlement) AS absolute_difference,
 ROW_NUMBER() OVER (PARTITION BY provider ORDER BY ABS(actual_settlement-expected_settlement) DESC, transaction_id) AS provider_rank
 FROM transactions WHERE ROUND(actual_settlement-expected_settlement,2)<>0
)
SELECT * FROM discrepancies WHERE provider_rank<=10 ORDER BY provider,provider_rank;

SELECT provider, COUNT(*) AS attempts,
 SUM(CASE WHEN actual_settlement IS NULL OR expected_settlement IS NULL THEN 1 ELSE 0 END) AS missing_settlement,
 COUNT(*)-COUNT(DISTINCT transaction_id) AS duplicate_ids
FROM transactions GROUP BY provider ORDER BY provider;
