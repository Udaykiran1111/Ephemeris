-- Data action (requires 006; approved by the owner 2026-11-24):
-- suppress three decay alerts whose element sets give a perigee below 0 km
-- (physically impossible; the element sets are invalid) as 'invalid_elements'.
--   403425  CLUSTER II-FM8 (TANGO), NORAD 26464: perigee -21.143 -> -101.495 km
--   396857  CLUSTER II-FM7 (SAMBA), NORAD 26410: perigee -11.05  ->  -36.449 km
--   396858  CLUSTER II-FM8 (TANGO), NORAD 26464: perigee  29.914 ->   -8.816 km
-- Rows are NOT deleted and NOT closed; status, severity, values and detail are unchanged.
-- Guarded per alert: aborts (nothing changes) unless every row still carries its reviewed
-- signature and is unsuppressed.

BEGIN;

DO $$
DECLARE
    sig record;
    n integer;
BEGIN
    FOR sig IN
        SELECT * FROM (VALUES
            (403425::bigint, 186522::bigint, 26464, -21.143::float, -101.495::float),
            (396857::bigint, 186521::bigint, 26410, -11.05::float,   -36.449::float),
            (396858::bigint, 186522::bigint, 26464,  29.914::float,   -8.816::float)
        ) AS t(alert_id, entity_id, norad_id, prev_perigee, curr_perigee)
    LOOP
        SELECT count(*) INTO n
        FROM alerts a JOIN entities e ON e.id = a.entity_id
        WHERE a.id = sig.alert_id
          AND a.rule = 'orbit_decay_anomaly'
          AND a.entity_id = sig.entity_id
          AND e.norad_id = sig.norad_id
          AND (a.detail->>'prev_perigee_km')::float = sig.prev_perigee
          AND (a.detail->>'curr_perigee_km')::float = sig.curr_perigee
          AND a.suppressed_reason IS NULL;
        IF n <> 1 THEN
            RAISE EXCEPTION 'alert % does not match the reviewed signature (found %); aborting', sig.alert_id, n;
        END IF;
    END LOOP;
END $$;

UPDATE alerts
SET suppressed_reason = 'invalid_elements'
WHERE id IN (403425, 396857, 396858);

COMMIT;
