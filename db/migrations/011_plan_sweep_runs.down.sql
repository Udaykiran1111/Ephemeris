-- Down for 011 (plan_sweep_runs). Refuses while any sweep is stored: export and review them first.
BEGIN;

DO $$
BEGIN
    IF to_regclass('public.plan_sweep_runs') IS NOT NULL
       AND EXISTS (SELECT 1 FROM plan_sweep_runs) THEN
        RAISE EXCEPTION 'plan_sweep_runs has rows; export and review them before reverting 011';
    END IF;
END $$;

DROP TABLE IF EXISTS plan_sweep_runs;                 -- drops its triggers and indexes
DROP FUNCTION IF EXISTS plan_sweep_runs_retain();
DROP FUNCTION IF EXISTS plan_sweep_runs_no_update();
DELETE FROM schema_migrations WHERE version = '011';

COMMIT;
