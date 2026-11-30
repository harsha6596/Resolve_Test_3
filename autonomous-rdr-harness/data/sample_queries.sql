-- Read-only examples for the DB subagent.
SELECT vin, submission_id, rdr_id, dealer_id, status, sale_type,
       customer_name, delivery_date, retry_count, correlation_id, source_type
FROM rdr_records
WHERE vin = '4T1R11AK6TA900101';

SELECT vin, submission_id, rdr_id, status, sale_type, last_error
FROM rdr_records WHERE status IN ('REJECTED', 'BLOCKED');

SELECT status, COUNT(*) AS records FROM rdr_records GROUP BY status ORDER BY records DESC;

-- Verify a potentially unsafe request: target VIN already exists.
SELECT vin, rdr_id, dealer_id FROM rdr_records
WHERE vin IN ('4T1R11AK0TA900109','4T1R11AK9TA900111');

-- Example of a PREVIEW ONLY of a conditional customer-name correction.
-- The transaction intentionally ROLLS BACK. Require identity verification and
-- approval before changing it to COMMIT in a controlled environment.
BEGIN IMMEDIATE;
UPDATE rdr_records
   SET customer_name = 'Avery C. Collins',
       row_version = row_version + 1,
       last_updated = '2026-11-23T21:00:00.000Z'
 WHERE vin = '4T1R11AK1TA900104'
   AND customer_name = 'Avery Collins'
   AND row_version = 1;
SELECT changes() AS rows_updated;
SELECT vin, customer_name, row_version FROM rdr_records
WHERE vin = '4T1R11AK1TA900104';
ROLLBACK;

-- Do not directly edit VIN, RDR ID, submission ID, transaction status, or retry history.
-- Use approved business workflows for corrections/recovery instead.
