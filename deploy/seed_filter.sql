-- Clean public seed: run ONLY on the temporary build database made by deploy/make_seed.sh (it checks the name),
-- never on live. Keeps: entities, CelesTrak element sets, SATCAT staging, the quarantine list, CelesTrak ingestion
-- ledger, real alerts. Removes everything private, derived from Space-Track, synthetic, or tied to people.
\set ON_ERROR_STOP on
BEGIN;

DO $$
BEGIN
    IF current_database() NOT LIKE 'ephemeris\_seed\_build%' THEN
        RAISE EXCEPTION 'seed_filter.sql runs only on an ephemeris_seed_build* database, not %', current_database();
    END IF;
END $$;

-- 1. Space-Track-derived rows (shared scope must hold CelesTrak only). Quarantine rows of removed sets go first.
DELETE FROM element_set_quarantine q USING tle_history t
 WHERE q.tle_history_id = t.id AND t.source <> 'celestrak';
DELETE FROM tle_history WHERE source <> 'celestrak';
DELETE FROM ingestion_runs WHERE source <> 'celestrak';

-- 2. People and their activity: accounts (incl. the demo `alice`), cases, audit trail, subscriptions.
TRUNCATE case_alerts, cases, audit_log, users, launch_subscriptions RESTART IDENTITY;

-- 3. Plan work (trajectories, screens, sweeps): user data, partly synthetic test runs. plan_trajectories carries
--    an immutability trigger (no UPDATE/DELETE/TRUNCATE); it is lifted only here, on the build copy, and restored.
ALTER TABLE plan_trajectories DISABLE TRIGGER USER;
TRUNCATE plan_screen_results, plan_trajectories, plan_sweep_runs RESTART IDENTITY CASCADE;
ALTER TABLE plan_trajectories ENABLE TRIGGER USER;

-- 4. Synthetic / test alerts (migration 005 marked them).
DELETE FROM alerts WHERE suppressed_reason = 'synthetic_test_data';
-- No account names leave the laptop: alert marks by the owner's accounts are cleared (S5 B3).
UPDATE alerts SET acknowledged_by = NULL WHERE acknowledged_by IS NOT NULL;
UPDATE alerts SET closed_by = NULL WHERE closed_by IS NOT NULL;

-- 5. Legacy tables no code reads (not created by any migration).
DROP TABLE IF EXISTS launch_conjunctions, launch_plans, entities_v2;

-- 6. Ingestion scheduler starts OFF on the new host; the owner turns it on (docs/DEPLOY_ORACLE.md).
UPDATE ingestion_scheduler SET enabled = false, halted_at = NULL, halted_reason = NULL,
       updated_at = now(), updated_by = 'seed (make_seed.sh)';

COMMIT;

-- 7. Extensions the app never uses (PostGIS geocoder / topology and their schemas); postgis itself stays.
DROP EXTENSION IF EXISTS postgis_tiger_geocoder CASCADE;
DROP EXTENSION IF EXISTS postgis_topology CASCADE;
DROP EXTENSION IF EXISTS fuzzystrmatch;
DROP SCHEMA IF EXISTS tiger CASCADE;
DROP SCHEMA IF EXISTS tiger_data CASCADE;
DROP SCHEMA IF EXISTS topology CASCADE;
