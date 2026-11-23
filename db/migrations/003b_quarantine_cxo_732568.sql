-- Data action (not schema): quarantine tle_history id 732568 (CXO, NORAD 25867).
-- Epoch 2026-11-24 01:03:00.298948Z was 19.4 h after its fetch time and in the
-- future at review (2026-11-23). The row itself is not modified or deleted.
-- Guarded: aborts unless the row still has exactly the reviewed identity.

BEGIN;

DO $$
DECLARE
    r RECORD;
BEGIN
    SELECT t.id, e.norad_id, t.epoch, t.fetched_at INTO r
    FROM tle_history t JOIN entities e ON e.id = t.entity_id
    WHERE t.id = 732568;
    IF r.id IS NULL OR r.norad_id <> 25867
       OR r.epoch <> '2026-11-24 01:03:00.298948+00'::timestamptz THEN
        RAISE EXCEPTION 'tle_history 732568 does not match the reviewed CXO element set; aborting';
    END IF;
END $$;

INSERT INTO element_set_quarantine (tle_history_id, reason, quarantined_by, evidence)
SELECT t.id,
       'future_dated_epoch: epoch 19.4 h after fetch, in the future at review',
       'remediation-step3',
       jsonb_build_object('norad_id', 25867, 'name', 'CXO',
                          'epoch', t.epoch, 'fetched_at', t.fetched_at,
                          'reviewed_at', now(), 'approved_in', 'Step 3 approval 2026-11-24')
FROM tle_history t
WHERE t.id = 732568
ON CONFLICT (tle_history_id) DO NOTHING;

COMMIT;
