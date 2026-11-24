-- Down for 006. Refuses while any row still uses 'invalid_elements' (never rewrites data silently).

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM alerts WHERE suppressed_reason = 'invalid_elements') THEN
        RAISE EXCEPTION 'alerts still suppressed as invalid_elements; review them before reverting 006';
    END IF;
END $$;

ALTER TABLE alerts DROP CONSTRAINT IF EXISTS alerts_suppressed_reason_check;
ALTER TABLE alerts ADD CONSTRAINT alerts_suppressed_reason_check
    CHECK (suppressed_reason IS NULL OR suppressed_reason IN (
        'same_assembly:registry:ISS', 'same_assembly:registry:CSS',
        'same_assembly:co_moving', 'superseded_by_ingestion_status',
        'synthetic_test_data'));

DELETE FROM schema_migrations WHERE version = '006';

COMMIT;
