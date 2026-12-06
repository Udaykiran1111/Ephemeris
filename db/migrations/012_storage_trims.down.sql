-- Down for 012. Recreates the index and restores NOT NULL on raw_payload.
-- OMM rows written after 012 have raw_payload NULL; NOT NULL can only return if they hold a value again, so this
-- copies `omm` into raw_payload for exactly those rows: the same bytes the column held for every OMM row before
-- 012 (it was always bound to the same parameter as omm). No other column or row is changed.
BEGIN;

UPDATE tle_history SET raw_payload = omm
WHERE raw_payload IS NULL AND element_format = 'OMM' AND omm IS NOT NULL;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM tle_history WHERE raw_payload IS NULL) THEN
        RAISE EXCEPTION 'rows with NULL raw_payload and no omm exist; review them before reverting 012';
    END IF;
END $$;

ALTER TABLE tle_history ALTER COLUMN raw_payload SET NOT NULL;
COMMENT ON COLUMN tle_history.raw_payload IS NULL;
CREATE INDEX IF NOT EXISTS idx_tle_entity_epoch ON tle_history (entity_id, epoch DESC);
DELETE FROM schema_migrations WHERE version = '012';

COMMIT;
