-- Down for 007. Refuses while either table holds rows: stored trajectories and screen results
-- are records, so they are never dropped silently. Only an empty install can be reverted.

BEGIN;

DO $$
BEGIN
    IF to_regclass('public.plan_screen_results') IS NOT NULL
       AND EXISTS (SELECT 1 FROM plan_screen_results) THEN
        RAISE EXCEPTION 'plan_screen_results has rows; export and review them before reverting 007';
    END IF;
    IF to_regclass('public.plan_trajectories') IS NOT NULL
       AND EXISTS (SELECT 1 FROM plan_trajectories) THEN
        RAISE EXCEPTION 'plan_trajectories has rows; export and review them before reverting 007';
    END IF;
END $$;

DROP TABLE IF EXISTS plan_screen_results;
DROP TABLE IF EXISTS plan_trajectories;
DROP FUNCTION IF EXISTS plan_trajectories_immutable();
DELETE FROM schema_migrations WHERE version = '007';

COMMIT;
