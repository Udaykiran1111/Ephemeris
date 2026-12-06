-- 012: storage trims (measured on scratch in docs/step_ops_scratch_report.md § 3).
--
-- (a) tle_history.raw_payload becomes nullable. For every OMM row the pipeline wrote it as a byte-identical copy
--     of `omm` (pipeline/normalize_omm.py and pipeline/spacetrack_gp.py bind the same parameter to both), and no
--     code reads it. After this migration the pipeline writes NULL for new OMM rows (it checks the column's
--     nullability itself, so the same code runs before and after 012). Existing rows are NOT touched:
--     rows are never modified. The OMM provenance hash is computed from `omm`, so nothing becomes unverifiable.
-- (b) Drop idx_tle_entity_epoch (entity_id, epoch DESC): it duplicates the unique index
--     tle_history_entity_id_epoch_key (entity_id, epoch), which serves the same lookups by a backward scan
--     (plans checked on the scratch copy before and after).
--
-- Apply only after a fresh pg_dump (standing rule 4) and a scratch test. NOT applied to live.
BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM schema_migrations WHERE version = '012') THEN
        RAISE EXCEPTION '012 is already applied';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_indexes WHERE indexname = 'tle_history_entity_id_epoch_key') THEN
        RAISE EXCEPTION 'unique index tle_history_entity_id_epoch_key is missing; refusing to drop its duplicate';
    END IF;
END $$;

ALTER TABLE tle_history ALTER COLUMN raw_payload DROP NOT NULL;
COMMENT ON COLUMN tle_history.raw_payload IS
    'Legacy TLE rows: the original payload. OMM rows written before 012: a copy of omm. OMM rows after 012: NULL '
    '(the element set is in omm, byte for byte; provenance hash over omm).';

DROP INDEX IF EXISTS idx_tle_entity_epoch;

INSERT INTO schema_migrations (version, description)
VALUES ('012', 'storage trims: raw_payload nullable (NULL for new OMM rows), drop duplicate idx_tle_entity_epoch');

COMMIT;
