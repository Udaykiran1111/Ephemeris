-- Data action (requires 004; run only with explicit approval):
-- convert legacy 'dismissed' alerts to 'closed' with reason 'legacy dismiss'.
-- Status at review (2026-11-24): 0 dismissed alerts on live, so this is a no-op today.
-- Original status is preserved in detail->'legacy_status' for audit.

BEGIN;

DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n FROM alerts WHERE status = 'dismissed';
    RAISE NOTICE 'legacy dismissed alerts to convert: %', n;
END $$;

UPDATE alerts
SET status       = 'closed',
    closed_at    = now(),
    closed_by    = 'legacy-migration-004',
    close_reason = 'legacy dismiss',
    detail       = detail || jsonb_build_object('legacy_status', 'dismissed')
WHERE status = 'dismissed';

COMMIT;
