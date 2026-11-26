-- 011: persisted Plan V2 window sweeps (step B6; docs/plan_v2_b6_persistence.md).
--
-- One row per finished sweep job (COMPLETED, FAILED, CANCELLED or STOPPED). The summary the UI needs
-- (per-second verdict runs, per-second closest-approach arrays, intervals, unresolved list) is stored as
-- gzip-compressed JSON in summary_gzip; everything a list view needs is in plain columns.
--
-- Visibility (enforced by the API): a row is returned only to owner_user_id; an owner-scope row
-- (data_scope = 'owner', i.e. it read Space-Track-only element sets) is never returned in shared scope,
-- never exported, and must not exist on the public deployment (deployment check).
--
-- Retention (owner decision 2026-11-26): the newest 20 rows per owner_user_id are kept; older rows are
-- DELETED by the AFTER INSERT trigger below. This is the one table where rows are deleted, by explicit
-- owner decision (standing rule 1 otherwise applies). Rows are never updated (BEFORE UPDATE trigger).
--
-- Additive only: no existing table, view or row is changed.

BEGIN;

CREATE TABLE IF NOT EXISTS plan_sweep_runs (
    id                    bigserial   PRIMARY KEY,
    created_at            timestamptz NOT NULL DEFAULT now(),
    owner_user_id         text        NOT NULL CHECK (length(owner_user_id) BETWEEN 1 AND 200),
    data_scope            text        NOT NULL DEFAULT 'shared' CHECK (data_scope IN ('shared', 'owner')),
    element_sources       jsonb,
    status                text        NOT NULL CHECK (status IN ('COMPLETED', 'FAILED', 'CANCELLED', 'STOPPED')),
    kind                  text        NOT NULL CHECK (kind IN ('window', 'single')),
    name                  text        CHECK (name IS NULL OR length(name) <= 120),
    trajectory_sha256     text        NOT NULL CHECK (trajectory_sha256 ~ '^[0-9a-f]{64}$'),
    synthetic             boolean     NOT NULL,
    window_start_utc      timestamptz NOT NULL,
    window_end_utc        timestamptz NOT NULL,
    liftoff_times         integer     CHECK (liftoff_times IS NULL OR liftoff_times >= 1),
    radius_model_name     text        NOT NULL,
    radius_model          text,
    max_element_age_days  real        NOT NULL CHECK (max_element_age_days > 0),
    element_snapshot_utc  timestamptz,
    catalogue_snapshot    jsonb       NOT NULL DEFAULT '{}'::jsonb,
    window_outcome        text        CHECK (window_outcome IS NULL OR window_outcome IN ('CLOSE_APPROACH', 'CANNOT_SCREEN', 'CLEAR')),
    liftoff_seconds       jsonb,
    unresolved_total      integer     CHECK (unresolved_total IS NULL OR unresolved_total >= 0),
    summary_gzip          bytea,
    summary_bytes         integer     CHECK (summary_bytes IS NULL OR summary_bytes > 0),
    summary_sha256        text        CHECK (summary_sha256 IS NULL OR summary_sha256 ~ '^[0-9a-f]{64}$'),
    error                 text,
    engine                jsonb,
    CONSTRAINT plan_sweep_runs_window_order CHECK (window_end_utc >= window_start_utc),
    CONSTRAINT plan_sweep_runs_summary_iff_completed CHECK ((status = 'COMPLETED') = (summary_gzip IS NOT NULL)),
    CONSTRAINT plan_sweep_runs_summary_meta CHECK (
        (summary_gzip IS NULL) = (summary_bytes IS NULL) AND (summary_gzip IS NULL) = (summary_sha256 IS NULL))
);

CREATE INDEX IF NOT EXISTS plan_sweep_runs_owner_recent ON plan_sweep_runs (owner_user_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS plan_sweep_runs_owner_scope ON plan_sweep_runs (id) WHERE data_scope = 'owner';

COMMENT ON TABLE plan_sweep_runs IS
    'Plan V2 window sweeps (B6). Visible only to owner_user_id; newest 20 per user kept (older deleted on insert); never updated';
COMMENT ON COLUMN plan_sweep_runs.owner_user_id IS 'JWT subject of the user who started the sweep; the only user who can read it';
COMMENT ON COLUMN plan_sweep_runs.data_scope IS 'owner = read at least one Space-Track-only element set: owner only, never exported';
COMMENT ON COLUMN plan_sweep_runs.trajectory_sha256 IS 'SHA-256 of the V2 trajectory as canonical JSON (sorted keys, no spaces, UTF-8)';
COMMENT ON COLUMN plan_sweep_runs.element_snapshot_utc IS 'Newest successful required-group fetch (ingestion status last_success_at) the sweep read';
COMMENT ON COLUMN plan_sweep_runs.catalogue_snapshot IS 'Ingestion run ids and finish times per feed, as for plan_screen_results';
COMMENT ON COLUMN plan_sweep_runs.summary_gzip IS 'gzip(JSON) of the sweep summary (or single-liftoff result); NULL unless COMPLETED';
COMMENT ON COLUMN plan_sweep_runs.summary_sha256 IS 'SHA-256 of the uncompressed summary JSON';

-- Retention: keep the newest 20 rows per owner_user_id (ties broken by id).
CREATE OR REPLACE FUNCTION plan_sweep_runs_retain() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM plan_sweep_runs
    WHERE owner_user_id = NEW.owner_user_id
      AND id NOT IN (
          SELECT id FROM plan_sweep_runs
          WHERE owner_user_id = NEW.owner_user_id
          ORDER BY created_at DESC, id DESC
          LIMIT 20);
    RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION plan_sweep_runs_no_update() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'plan_sweep_runs rows are never updated (insert a new sweep instead)';
END $$;

DROP TRIGGER IF EXISTS plan_sweep_runs_retain ON plan_sweep_runs;
CREATE TRIGGER plan_sweep_runs_retain AFTER INSERT ON plan_sweep_runs
    FOR EACH ROW EXECUTE FUNCTION plan_sweep_runs_retain();
DROP TRIGGER IF EXISTS plan_sweep_runs_no_update ON plan_sweep_runs;
CREATE TRIGGER plan_sweep_runs_no_update BEFORE UPDATE ON plan_sweep_runs
    FOR EACH ROW EXECUTE FUNCTION plan_sweep_runs_no_update();

INSERT INTO schema_migrations (version, description)
VALUES ('011', 'plan_sweep_runs: persisted Plan V2 sweeps (owner-only, newest 20 per user)')
ON CONFLICT (version) DO NOTHING;

COMMIT;
