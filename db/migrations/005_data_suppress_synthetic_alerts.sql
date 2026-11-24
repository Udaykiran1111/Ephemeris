-- Data action (requires 005; run only with approval):
-- suppress the 6 synthetic alerts written to live by test scripts on 2026-08-14.
-- Rows are NOT deleted and NOT closed; status, values and detail are unchanged.
-- Guarded: aborts unless every id still carries its reviewed signature.

BEGIN;

DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n FROM alerts a
    WHERE (a.id IN (396844, 396846, 396848)
           AND a.rule = 'conjunction_risk' AND a.trigger_value = 3.42
           AND a.entity_id = 201534 AND a.related_entity_id = 186516)
       OR (a.id IN (396847, 396849)
           AND a.rule = 'co_orbital_proximity' AND a.trigger_value = 3.42
           AND a.entity_id = 201534 AND a.related_entity_id = 186516
           AND a.detail->>'note' = 'Close approach coincides with a recent maneuver -- consistent with deliberate rendezvous.')
       OR (a.id = 396850
           AND a.rule = 'maneuver_detected' AND a.entity_id = 186516
           AND a.detail->>'note' = 'Deduplication test maneuver');
    IF n <> 6 THEN
        RAISE EXCEPTION 'expected 6 synthetic alerts with the reviewed signatures, found %; aborting', n;
    END IF;
END $$;

UPDATE alerts
SET suppressed_reason = 'synthetic_test_data'
WHERE id IN (396844, 396846, 396847, 396848, 396849, 396850);

COMMIT;
