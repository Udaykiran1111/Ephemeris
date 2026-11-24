-- Live-safe trigger check for migration 007: everything happens inside one transaction that is
-- ROLLED BACK at the end, so the throwaway row never persists (the table stays as it was).
-- Each forbidden statement runs in its own exception block (a subtransaction), so a rejection
-- does not abort the outer transaction.

BEGIN;

DO $$
DECLARE
    sha text := repeat('0', 63) || 'f';       -- obviously synthetic hash
    n integer;
BEGIN
    INSERT INTO plan_trajectories (sha256, source_format, raw_content, size_bytes, reference_frame,
                                   reference_epoch_utc, state_count, normalized, created_by)
    VALUES (sha, 'OEM', 'rollback-test', 13, 'TEME', now(), 2, '{}'::jsonb, 'verify_007_trigger_rollback');
    RAISE NOTICE 'insert throwaway row: ok';

    BEGIN
        UPDATE plan_trajectories SET created_by = 'x' WHERE sha256 = sha;
        RAISE EXCEPTION 'UPDATE was NOT blocked';
    EXCEPTION WHEN restrict_violation THEN
        RAISE NOTICE 'UPDATE blocked: %', SQLERRM;
    END;

    BEGIN
        DELETE FROM plan_trajectories WHERE sha256 = sha;
        RAISE EXCEPTION 'DELETE was NOT blocked';
    EXCEPTION WHEN restrict_violation THEN
        RAISE NOTICE 'DELETE blocked: %', SQLERRM;
    END;

    BEGIN
        TRUNCATE plan_trajectories CASCADE;
        RAISE EXCEPTION 'TRUNCATE was NOT blocked';
    EXCEPTION WHEN restrict_violation THEN
        RAISE NOTICE 'TRUNCATE blocked: %', SQLERRM;
    END;

    SELECT count(*) INTO n FROM plan_trajectories WHERE sha256 = sha AND created_by = 'verify_007_trigger_rollback';
    RAISE NOTICE 'throwaway row still intact inside the transaction: %', n = 1;
END $$;

ROLLBACK;

SELECT 'after rollback, throwaway rows: ' || count(*) FROM plan_trajectories WHERE created_by = 'verify_007_trigger_rollback';
