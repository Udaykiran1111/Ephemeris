-- 010: private-data boundary for Space-Track-derived data (Step 16; docs/step14_spacetrack_plan.md 2.1).
--
-- Space-Track User Agreement: no transfer of data "including the analysis of data" to any other entity.
-- Shared readers (public, other users, alerts, assistant, exports) read tle_history_shared; only the
-- owner scope reads tle_history_owner. Additive only: one nullable column, two views, two plan-screen
-- columns with defaults. No row is updated or deleted.

BEGIN;

-- A Space-Track row that CelesTrak later delivers identically (same entity, same epoch) is skipped by
-- the UNIQUE (entity_id, epoch) constraint; the CelesTrak writer then stamps this column, and the
-- element set becomes shareable (independently obtained from CelesTrak).
ALTER TABLE tle_history ADD COLUMN IF NOT EXISTS celestrak_confirmed_at timestamptz;
COMMENT ON COLUMN tle_history.celestrak_confirmed_at IS
    'Set when CelesTrak delivered this exact element set after it was stored from Space-Track; makes it shareable';

-- tle_history_usable was created as SELECT t.* (003b), so its column list is fixed at creation; re-expand it
-- so the new column is visible. CREATE OR REPLACE may only append columns, which is exactly this case;
-- the definition is otherwise unchanged (minus quarantined sets).
CREATE OR REPLACE VIEW tle_history_usable AS
SELECT t.*
FROM tle_history t
WHERE NOT EXISTS (
    SELECT 1 FROM element_set_quarantine q WHERE q.tle_history_id = t.id
);
COMMENT ON VIEW tle_history_usable IS
    'tle_history minus quarantined element sets. Application reads go through tle_history_shared / tle_history_owner (010).';

CREATE OR REPLACE VIEW tle_history_shared AS
SELECT u.*
FROM tle_history_usable u
WHERE u.source <> 'space-track' OR u.celestrak_confirmed_at IS NOT NULL;
COMMENT ON VIEW tle_history_shared IS
    'Usable element sets that may be shown to anyone: excludes Space-Track-only rows (User Agreement)';

CREATE OR REPLACE VIEW tle_history_owner AS
SELECT u.* FROM tle_history_usable u;
COMMENT ON VIEW tle_history_owner IS
    'All usable element sets, including Space-Track-only rows: account holder only, never exported';

ALTER TABLE plan_screen_results ADD COLUMN IF NOT EXISTS data_scope text NOT NULL DEFAULT 'shared';
ALTER TABLE plan_screen_results ADD COLUMN IF NOT EXISTS element_sources jsonb;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'plan_screen_results_data_scope_check') THEN
        ALTER TABLE plan_screen_results
            ADD CONSTRAINT plan_screen_results_data_scope_check CHECK (data_scope IN ('shared', 'owner'));
    END IF;
END $$;
COMMENT ON COLUMN plan_screen_results.data_scope IS
    'owner = the screen used at least one Space-Track-only element set: owner only, not exportable';
COMMENT ON COLUMN plan_screen_results.element_sources IS
    'Count of screened element sets by source, e.g. {"celestrak": 19480, "space-track": 812}';

INSERT INTO schema_migrations (version, description)
VALUES ('010', 'private-data boundary: tle_history_shared/owner views, celestrak_confirmed_at, plan screen data_scope')
ON CONFLICT (version) DO NOTHING;

COMMIT;
