-- Down for 013. Refuses while monitor runs are recorded: export and review them first.
BEGIN;

DO $$
BEGIN
    IF to_regclass('public.monitor_runs') IS NOT NULL AND EXISTS (SELECT 1 FROM monitor_runs) THEN
        RAISE EXCEPTION 'monitor_runs has rows; export and review them before reverting 013';
    END IF;
END $$;

DROP TABLE IF EXISTS monitor_runs;
DROP TABLE IF EXISTS monitor_control;
DELETE FROM schema_migrations WHERE version = '013';

COMMIT;
