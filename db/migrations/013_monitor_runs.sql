-- 013: alert monitors as a separate one-shot process (python -m backend.monitors --once).
--
-- monitor_runs     one ledger row per run: start/end UTC, status, alerts written per job, exit reason.
-- monitor_control  one row: the database kill switch (created DISABLED; the env switch EPHEMERIS_MONITORS_ENABLED
--                  must also be true). Turning it off stops the next run immediately, without touching files.
--
-- Additive only; no existing table or row is changed. Tested on scratch; NOT applied to live.
BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM schema_migrations WHERE version = '013') THEN
        RAISE EXCEPTION '013 is already applied';
    END IF;
END $$;

CREATE TABLE monitor_runs (
    id              bigserial PRIMARY KEY,
    run_id          uuid        NOT NULL UNIQUE,
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    status          text        NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'success', 'failed', 'skipped')),
    jobs            text[]      NOT NULL DEFAULT '{}',           -- jobs actually run: anomaly, conjunction
    alerts_written  integer     NOT NULL DEFAULT 0,
    detail          jsonb       NOT NULL DEFAULT '{}'::jsonb,    -- per-job counts, skip reason, error text
    host            text,
    pid             integer
);
CREATE INDEX monitor_runs_finished_idx ON monitor_runs (finished_at DESC) WHERE status = 'success';

CREATE TABLE monitor_control (
    id          integer PRIMARY KEY CHECK (id = 1),
    enabled     boolean     NOT NULL DEFAULT false,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    updated_by  text        NOT NULL DEFAULT 'migration 013'
);
INSERT INTO monitor_control (id, enabled) VALUES (1, false);

INSERT INTO schema_migrations (version, description)
VALUES ('013', 'alert monitors: monitor_runs ledger and monitor_control kill switch (created disabled)');

COMMIT;
