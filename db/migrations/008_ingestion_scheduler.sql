-- Migration 008: controlled ingestion scheduler state (kill switch + visible state).
-- Requires 007. Additive and idempotent; changes no existing table or row.
-- One row (id = 1). The scheduler runs only when BOTH the env var EPHEMERIS_SCHEDULER_ENABLED=true
-- AND enabled = true here, and halted_at IS NULL. Created DISABLED.

BEGIN;

CREATE TABLE IF NOT EXISTS ingestion_scheduler (
    id               smallint    PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    enabled          boolean     NOT NULL DEFAULT false,
    halted_at        timestamptz,
    halted_reason    text,
    last_tick_at     timestamptz,
    last_tick_result jsonb       NOT NULL DEFAULT '{}'::jsonb,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    updated_by       text
);

INSERT INTO ingestion_scheduler (id, enabled, updated_by)
VALUES (1, false, 'migration 008')
ON CONFLICT (id) DO NOTHING;

INSERT INTO schema_migrations (version, description)
VALUES ('008', 'ingestion_scheduler kill switch (disabled by default)')
ON CONFLICT (version) DO NOTHING;

COMMIT;
