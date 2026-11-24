-- Migration 005: allow suppressed_reason = 'synthetic_test_data'
-- Requires 004. Constraint-only; no row is changed. Re-runnable.
-- Context: archive/tmp_2026/DESTRUCTIVE_do_not_run/test_forced_correlation.py and
-- test_deduplication.py inserted synthetic alerts into the live database on 2026-08-14
-- (see docs/step4b_synthetic_alerts.md). They are suppressed, never deleted.

BEGIN;

ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_suppressed_reason_check;
ALTER TABLE alerts ADD CONSTRAINT alerts_suppressed_reason_check
    CHECK (suppressed_reason IS NULL OR suppressed_reason IN (
        'same_assembly:registry:ISS', 'same_assembly:registry:CSS',
        'same_assembly:co_moving', 'superseded_by_ingestion_status',
        'synthetic_test_data'));

INSERT INTO schema_migrations (version, description)
VALUES ('005', 'suppressed_reason: synthetic_test_data')
ON CONFLICT (version) DO NOTHING;

COMMIT;
