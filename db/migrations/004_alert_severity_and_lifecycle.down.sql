-- Rollback for 004. Refuses once lifecycle data exists (closed alerts or any
-- acknowledgement/closure attribution), because dropping those columns would
-- destroy analyst decisions. Severity/suppression columns are recomputable.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM alerts
               WHERE status = 'closed' OR acknowledged_by IS NOT NULL OR closed_by IS NOT NULL) THEN
        RAISE EXCEPTION 'Rollback refused: alerts carry acknowledge/close data recorded under 004';
    END IF;
END $$;

DROP INDEX IF EXISTS idx_alerts_default_view;
DROP INDEX IF EXISTS idx_alerts_rule_created;
ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_ack_fields_check;
ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_closed_fields_check;
ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_suppressed_reason_check;
ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_severity_check;
ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_status_check;
ALTER TABLE alerts ADD CONSTRAINT alerts_status_check
    CHECK (status IN ('open', 'acknowledged', 'dismissed'));
ALTER TABLE alerts
    DROP COLUMN IF EXISTS close_reason, DROP COLUMN IF EXISTS closed_at, DROP COLUMN IF EXISTS closed_by,
    DROP COLUMN IF EXISTS acknowledged_at, DROP COLUMN IF EXISTS acknowledged_by,
    DROP COLUMN IF EXISTS suppressed_reason, DROP COLUMN IF EXISTS severity_model,
    DROP COLUMN IF EXISTS severity_reason, DROP COLUMN IF EXISTS severity;

DELETE FROM schema_migrations WHERE version = '004';

COMMIT;
