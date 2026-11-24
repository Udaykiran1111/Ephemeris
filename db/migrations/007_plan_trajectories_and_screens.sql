-- Migration 007: immutable provided-trajectory storage + persisted screen results (Step 7).
-- Requires 006. Additive and idempotent: creates two tables, one trigger function, triggers,
-- indexes; changes no existing table or row. Re-runnable.
--
-- plan_trajectories: one row per distinct uploaded file, keyed by SHA-256 of the raw bytes.
--   Rows are immutable: a trigger rejects UPDATE, DELETE and TRUNCATE.
-- plan_screen_results: one row per screen run; references the trajectory hash and records the
--   catalogue snapshot (ingestion run ids, finish times, newest epochs) the verdict was based on.

BEGIN;

CREATE TABLE IF NOT EXISTS plan_trajectories (
    sha256              text        PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    source_format       text        NOT NULL CHECK (source_format IN ('OEM', 'PROVIDED_JSON')),
    raw_content         bytea       NOT NULL,
    size_bytes          integer     NOT NULL CHECK (size_bytes > 0),
    reference_frame     text        NOT NULL CHECK (reference_frame = 'TEME'),
    reference_epoch_utc timestamptz NOT NULL,
    state_count         integer     NOT NULL CHECK (state_count >= 2),
    normalized          jsonb       NOT NULL,          -- Provided Trajectory V1 JSON used for screening
    source_metadata     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at          timestamptz NOT NULL DEFAULT now(),
    created_by          text,
    CONSTRAINT plan_trajectories_size_matches CHECK (octet_length(raw_content) = size_bytes)
);

CREATE OR REPLACE FUNCTION plan_trajectories_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'plan_trajectories is immutable: % is not allowed (stored trajectories are keyed by the SHA-256 of their raw file)', TG_OP
        USING ERRCODE = 'restrict_violation';
END $$;

CREATE OR REPLACE TRIGGER plan_trajectories_no_update_delete
    BEFORE UPDATE OR DELETE ON plan_trajectories
    FOR EACH ROW EXECUTE FUNCTION plan_trajectories_immutable();

CREATE OR REPLACE TRIGGER plan_trajectories_no_truncate
    BEFORE TRUNCATE ON plan_trajectories
    FOR EACH STATEMENT EXECUTE FUNCTION plan_trajectories_immutable();

CREATE TABLE IF NOT EXISTS plan_screen_results (
    id                  bigserial   PRIMARY KEY,
    trajectory_sha256   text        NOT NULL REFERENCES plan_trajectories (sha256),
    verdict             text        NOT NULL CHECK (verdict IN ('CLEAR', 'CLOSE_APPROACH', 'CANNOT_SCREEN')),
    launch_time_utc     timestamptz NOT NULL,
    catalogue_snapshot  jsonb       NOT NULL,          -- ingestion run ids / finish times / newest epochs
    unresolved          jsonb       NOT NULL DEFAULT '[]'::jsonb,
    unresolved_total    integer     NOT NULL DEFAULT 0,
    result              jsonb       NOT NULL,          -- full screen result as returned by the API
    screening_model     text        NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    created_by          text
);

CREATE INDEX IF NOT EXISTS plan_screen_results_trajectory_idx ON plan_screen_results (trajectory_sha256);
CREATE INDEX IF NOT EXISTS plan_screen_results_created_idx ON plan_screen_results (created_at DESC);

INSERT INTO schema_migrations (version, description)
VALUES ('007', 'plan_trajectories (immutable, sha256) + plan_screen_results')
ON CONFLICT (version) DO NOTHING;

COMMIT;
