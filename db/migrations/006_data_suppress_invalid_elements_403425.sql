-- Data action (requires 006; run only with approval):
-- suppress decay alert 403425 (CLUSTER II-FM8 (TANGO), NORAD 26464) as 'invalid_elements'.
-- Its element sets give perigees of -21.1 km and -101.5 km (below 0 km: physically impossible).
-- The row is NOT deleted and NOT closed; status, severity, values and detail are unchanged.
-- Guarded: aborts unless the row still carries its reviewed signature and is unsuppressed.

BEGIN;

DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n
    FROM alerts a JOIN entities e ON e.id = a.entity_id
    WHERE a.id = 403425
      AND a.rule = 'orbit_decay_anomaly'
      AND a.entity_id = 186522
      AND e.norad_id = 26464
      AND (a.detail->>'curr_perigee_km')::float = -101.495
      AND (a.detail->>'prev_perigee_km')::float = -21.143
      AND a.suppressed_reason IS NULL;
    IF n <> 1 THEN
        RAISE EXCEPTION 'alert 403425 does not match the reviewed signature (found %); aborting', n;
    END IF;
END $$;

UPDATE alerts
SET suppressed_reason = 'invalid_elements'
WHERE id = 403425;

COMMIT;
