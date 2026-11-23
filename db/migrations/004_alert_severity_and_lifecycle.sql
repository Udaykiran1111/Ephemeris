-- Migration 004: stored alert severity, suppression, acknowledge/close lifecycle
-- Requires 003/003b. Additive: no existing value is changed. New columns are
-- NULL for existing rows until the separately approved backfill
-- (tools/db/backfill_alert_severity_004.py) fills severity/suppression.
-- Re-runnable. Rollback: 004_alert_severity_and_lifecycle.down.sql.

BEGIN;

ALTER TABLE alerts ADD COLUMN IF NOT EXISTS severity          TEXT;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS severity_reason   TEXT;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS severity_model    TEXT;   -- e.g. 'severity-v1'
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS suppressed_reason TEXT;   -- hidden from every default view
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS acknowledged_by   TEXT;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS acknowledged_at   TIMESTAMPTZ;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS closed_by         TEXT;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS closed_at         TIMESTAMPTZ;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS close_reason      TEXT;

DO $$
BEGIN
    -- Lifecycle: add 'closed'. 'dismissed' stays valid for legacy rows only;
    -- the API no longer writes it (legacy rows are converted by a separate,
    -- approved script).
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alerts_status_check'
               AND conrelid = 'alerts'::regclass
               AND pg_get_constraintdef(oid) NOT LIKE '%closed%') THEN
        ALTER TABLE alerts DROP CONSTRAINT alerts_status_check;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alerts_status_check'
                   AND conrelid = 'alerts'::regclass) THEN
        ALTER TABLE alerts ADD CONSTRAINT alerts_status_check
            CHECK (status IN ('open', 'acknowledged', 'closed', 'dismissed'));
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alerts_severity_check'
                   AND conrelid = 'alerts'::regclass) THEN
        ALTER TABLE alerts ADD CONSTRAINT alerts_severity_check
            CHECK (severity IS NULL OR severity IN ('critical', 'high', 'medium', 'low', 'info'));
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alerts_suppressed_reason_check'
                   AND conrelid = 'alerts'::regclass) THEN
        ALTER TABLE alerts ADD CONSTRAINT alerts_suppressed_reason_check
            CHECK (suppressed_reason IS NULL OR suppressed_reason IN (
                'same_assembly:registry:ISS', 'same_assembly:registry:CSS',
                'same_assembly:co_moving', 'superseded_by_ingestion_status'));
    END IF;

    -- A closed alert must say who closed it, when, and why.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alerts_closed_fields_check'
                   AND conrelid = 'alerts'::regclass) THEN
        ALTER TABLE alerts ADD CONSTRAINT alerts_closed_fields_check
            CHECK (status <> 'closed' OR (
                closed_at IS NOT NULL AND closed_by IS NOT NULL
                AND close_reason IS NOT NULL AND length(trim(close_reason)) > 0));
    END IF;

    -- Acknowledgement fields come as a pair (legacy acknowledged rows have neither).
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alerts_ack_fields_check'
                   AND conrelid = 'alerts'::regclass) THEN
        ALTER TABLE alerts ADD CONSTRAINT alerts_ack_fields_check
            CHECK ((acknowledged_by IS NULL) = (acknowledged_at IS NULL));
    END IF;
END $$;

-- Default alert view: unsuppressed, by severity and recency.
CREATE INDEX IF NOT EXISTS idx_alerts_default_view
    ON alerts (severity, status, created_at DESC)
    WHERE suppressed_reason IS NULL;
CREATE INDEX IF NOT EXISTS idx_alerts_rule_created
    ON alerts (rule, created_at DESC);

INSERT INTO schema_migrations (version, description)
VALUES ('004', 'alert severity, suppression, acknowledge/close lifecycle')
ON CONFLICT (version) DO NOTHING;

COMMIT;
