-- Migration 003: OMM element sets in tle_history + ingestion_runs ledger
-- Additive. No existing row is modified except receiving the default
-- element_format = 'TLE' (a catalog-only default in PostgreSQL 11+, no rewrite).
-- Safe to re-run: every step is guarded.
-- Rollback: 003_omm_elements_and_ingestion_runs.down.sql (only valid while no OMM rows exist).

BEGIN;

-- 0. Migration ledger (first versioned migration recorded here).
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    description TEXT NOT NULL
);

-- 1. tle_history can now hold either TLE lines or a CCSDS OMM record (CelesTrak GP JSON).
ALTER TABLE tle_history ADD COLUMN IF NOT EXISTS element_format TEXT NOT NULL DEFAULT 'TLE';
ALTER TABLE tle_history ADD COLUMN IF NOT EXISTS omm JSONB;

-- OMM rows have no TLE lines (catalogue numbers > 99999 cannot be expressed as TLE).
ALTER TABLE tle_history ALTER COLUMN line1 DROP NOT NULL;
ALTER TABLE tle_history ALTER COLUMN line2 DROP NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'tle_history_element_format_check'
                     AND conrelid = 'tle_history'::regclass) THEN
        ALTER TABLE tle_history
            ADD CONSTRAINT tle_history_element_format_check
            CHECK (element_format IN ('TLE', 'OMM'));
    END IF;

    -- Every row must carry exactly the payload its format declares.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'tle_history_elements_present_check'
                     AND conrelid = 'tle_history'::regclass) THEN
        ALTER TABLE tle_history
            ADD CONSTRAINT tle_history_elements_present_check
            CHECK (
                (element_format = 'TLE' AND line1 IS NOT NULL AND line2 IS NOT NULL)
             OR (element_format = 'OMM' AND omm IS NOT NULL AND jsonb_typeof(omm) = 'object')
            );
    END IF;
END $$;

-- 2. One row per pipeline stage execution. Drives the single "ingestion status".
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id                BIGSERIAL PRIMARY KEY,
    run_id            UUID NOT NULL,                 -- groups the stages of one pipeline run
    stage             TEXT NOT NULL CHECK (stage IN ('fetch', 'validate', 'normalize', 'snapshot')),
    source            TEXT NOT NULL CHECK (source IN ('celestrak', 'space-track')),
    feed_group        TEXT,                          -- e.g. 'stations'
    element_format    TEXT CHECK (element_format IN ('TLE', 'OMM')),
    request_url       TEXT,
    started_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at       TIMESTAMPTZ,
    status            TEXT NOT NULL CHECK (status IN (
                          'running',        -- stage in progress
                          'success',        -- stage completed with usable data
                          'not_modified',   -- CelesTrak 403 "has not updated since your last download"
                          'empty',          -- 200 with zero records
                          'http_error',     -- 403 (other), 404, 5xx, timeout
                          'parse_error',    -- body was not valid OMM JSON
                          'failed'          -- any other failure
                      )),
    http_status       INTEGER,
    records_received  INTEGER,
    records_valid     INTEGER,
    records_rejected  INTEGER,
    rows_inserted     INTEGER,
    newest_epoch      TIMESTAMPTZ,
    message           TEXT,
    detail            JSONB NOT NULL DEFAULT '{}'::jsonb,
    CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE INDEX IF NOT EXISTS idx_ingestion_runs_group_started
    ON ingestion_runs (source, feed_group, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_ingestion_runs_status_finished
    ON ingestion_runs (status, finished_at DESC);
CREATE INDEX IF NOT EXISTS idx_ingestion_runs_run_id
    ON ingestion_runs (run_id);

INSERT INTO schema_migrations (version, description)
VALUES ('003', 'OMM element sets in tle_history; ingestion_runs ledger')
ON CONFLICT (version) DO NOTHING;

COMMIT;
