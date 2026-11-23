-- Migration 003b: quarantine for element sets (rows are never deleted or modified)
-- Requires 003. Additive and re-runnable.
--
-- A quarantined tle_history row stays byte-identical in tle_history. Application
-- read paths use the view tle_history_usable, which excludes quarantined ids.
-- Releasing a row from quarantine = deleting its quarantine record (the
-- element set itself is untouched either way).

BEGIN;

CREATE TABLE IF NOT EXISTS element_set_quarantine (
    tle_history_id  BIGINT PRIMARY KEY REFERENCES tle_history(id) ON DELETE RESTRICT,
    reason          TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    quarantined_by  TEXT NOT NULL,
    quarantined_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    evidence        JSONB NOT NULL DEFAULT '{}'::jsonb   -- e.g. epoch/fetched_at at decision time
);

CREATE OR REPLACE VIEW tle_history_usable AS
SELECT t.*
FROM tle_history t
WHERE NOT EXISTS (
    SELECT 1 FROM element_set_quarantine q WHERE q.tle_history_id = t.id
);

COMMENT ON VIEW tle_history_usable IS
    'tle_history minus quarantined element sets; all application read paths use this view.';

INSERT INTO schema_migrations (version, description)
VALUES ('003b', 'element_set_quarantine table and tle_history_usable view')
ON CONFLICT (version) DO NOTHING;

COMMIT;
