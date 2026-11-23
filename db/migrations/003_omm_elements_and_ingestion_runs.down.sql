-- Rollback for migration 003. Refuses to run once any OMM row exists, because
-- restoring NOT NULL on line1/line2 would otherwise require deleting data.
-- ingestion_runs is RENAMED (not dropped) so the ledger is never lost.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM tle_history WHERE element_format = 'OMM' OR line1 IS NULL OR line2 IS NULL) THEN
        RAISE EXCEPTION 'Rollback refused: OMM rows exist in tle_history';
    END IF;
END $$;

ALTER TABLE tle_history DROP CONSTRAINT IF EXISTS tle_history_elements_present_check;
ALTER TABLE tle_history DROP CONSTRAINT IF EXISTS tle_history_element_format_check;
ALTER TABLE tle_history ALTER COLUMN line1 SET NOT NULL;
ALTER TABLE tle_history ALTER COLUMN line2 SET NOT NULL;
ALTER TABLE tle_history DROP COLUMN IF EXISTS omm;
ALTER TABLE tle_history DROP COLUMN IF EXISTS element_format;

ALTER TABLE IF EXISTS ingestion_runs RENAME TO ingestion_runs_rolled_back_003;

DELETE FROM schema_migrations WHERE version = '003';

COMMIT;
