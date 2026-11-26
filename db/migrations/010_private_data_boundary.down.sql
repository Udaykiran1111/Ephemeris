-- Down for 010. Refuses if any Space-Track row or owner screen exists (dropping the views would then
-- leave no shared/owner separation).
BEGIN;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM tle_history WHERE source = 'space-track') THEN
        RAISE EXCEPTION '010 down refused: Space-Track rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'plan_screen_results' AND column_name = 'data_scope') THEN
        IF EXISTS (SELECT 1 FROM plan_screen_results WHERE result->>'data_scope' = 'owner') THEN
            RAISE EXCEPTION '010 down refused: owner-only screens exist';
        END IF;
    END IF;
END $$;
DROP VIEW IF EXISTS tle_history_owner;
DROP VIEW IF EXISTS tle_history_shared;
-- Restore tle_history_usable without the new column (a view cannot drop columns with CREATE OR REPLACE).
DROP VIEW IF EXISTS tle_history_usable;
ALTER TABLE tle_history DROP COLUMN IF EXISTS celestrak_confirmed_at;
CREATE VIEW tle_history_usable AS
SELECT t.*
FROM tle_history t
WHERE NOT EXISTS (
    SELECT 1 FROM element_set_quarantine q WHERE q.tle_history_id = t.id
);
COMMENT ON VIEW tle_history_usable IS
    'tle_history minus quarantined element sets; all application read paths use this view.';
ALTER TABLE plan_screen_results DROP CONSTRAINT IF EXISTS plan_screen_results_data_scope_check;
ALTER TABLE plan_screen_results DROP COLUMN IF EXISTS element_sources;
ALTER TABLE plan_screen_results DROP COLUMN IF EXISTS data_scope;
DELETE FROM schema_migrations WHERE version = '010';
COMMIT;
