-- Synthetic RDR records: one primary table for DB-subagent tests.
-- Created from rdr_grid_static_data.json; the three primary incidents also match provided logs.
-- This is a demo snapshot, not a production data model.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS rdr_records (
    record_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    vin                TEXT NOT NULL UNIQUE CHECK (length(vin) = 17),
    dealer_id          TEXT NOT NULL,
    submission_id      TEXT NOT NULL UNIQUE,
    rdr_id             TEXT UNIQUE,             -- NULL when submission never created an RDR
    customer_name      TEXT,                    -- unknown for three log-matched cases
    sale_type          TEXT NOT NULL,           -- intentionally preserves invalid values on rejected submissions
    delivery_date      TEXT NOT NULL,           -- YYYY-MM-DD; synthetic fixture, log-derived for three main incidents
    status             TEXT NOT NULL CHECK (
                           status IN ('PENDING','REJECTED','BLOCKED','COMPLETED',
                                      'FAILED','RETRYING','CANCELLED')),
    transaction_state  TEXT NOT NULL CHECK (
                           transaction_state IN ('PENDING','NOT_CREATED','COMPLETED',
                                                 'FAILED','RETRYING','CANCELLED')),
    retry_count        INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    last_error         TEXT,
    correlation_id     TEXT NOT NULL UNIQUE,
    submitted_at       TEXT NOT NULL,           -- ISO-8601 UTC timestamp
    last_updated       TEXT NOT NULL,           -- ISO-8601 UTC timestamp
    source_type        TEXT NOT NULL CHECK (
                           source_type IN ('matched_to_provided_logs','grid_fixture_only')),
    row_version        INTEGER NOT NULL DEFAULT 1 CHECK (row_version > 0),
    CHECK (
        (status IN ('REJECTED','BLOCKED') AND rdr_id IS NULL AND transaction_state = 'NOT_CREATED')
        OR
        (status NOT IN ('REJECTED','BLOCKED') AND rdr_id IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_rdr_records_dealer ON rdr_records(dealer_id);
CREATE INDEX IF NOT EXISTS idx_rdr_records_status ON rdr_records(status);
CREATE INDEX IF NOT EXISTS idx_rdr_records_submitted ON rdr_records(submitted_at);
