-- Down for 008. Refuses while the scheduler is enabled (turn it off first).

BEGIN;

DO $$
BEGIN
    IF to_regclass('public.ingestion_scheduler') IS NOT NULL
       AND EXISTS (SELECT 1 FROM ingestion_scheduler WHERE enabled) THEN
        RAISE EXCEPTION 'ingestion_scheduler is enabled; disable it before reverting 008';
    END IF;
END $$;

DROP TABLE IF EXISTS ingestion_scheduler;
DELETE FROM schema_migrations WHERE version = '008';

COMMIT;
