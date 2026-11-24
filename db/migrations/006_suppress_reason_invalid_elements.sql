-- Migration 006: allow suppressed_reason = 'invalid_elements'
-- Requires 005. Constraint-only; no row is changed. Re-runnable.
-- Context: decay alerts derived from element sets whose perigee is below 0 km
-- (physically impossible; the element set is invalid). The decay rule now skips
-- such pairs (backend/anomaly.py, perigees_physically_valid); existing alerts are
-- suppressed by a separate, approved data action, never deleted.

BEGIN;

ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_suppressed_reason_check;
ALTER TABLE alerts ADD CONSTRAINT alerts_suppressed_reason_check
    CHECK (suppressed_reason IS NULL OR suppressed_reason IN (
        'same_assembly:registry:ISS', 'same_assembly:registry:CSS',
        'same_assembly:co_moving', 'superseded_by_ingestion_status',
        'synthetic_test_data', 'invalid_elements'));

INSERT INTO schema_migrations (version, description)
VALUES ('006', 'suppressed_reason: invalid_elements')
ON CONFLICT (version) DO NOTHING;

COMMIT;
