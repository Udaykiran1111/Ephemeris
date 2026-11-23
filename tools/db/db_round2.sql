-- Ephemeris database check, ROUND 2 (read-only: SELECT only).
-- Run:  docker compose exec -T db psql -U ephemeris -d ephemeris < db_round2.sql > round2.txt
-- Then send round2.txt. Nothing here is secret (no TLE lines, no credentials).
\pset pager off
\pset format aligned
SET default_transaction_read_only = on;
SET statement_timeout = '60s';

\echo '=== Q1. Coverage by object type x decayed x has-TLE x fresh (the real coverage question) ==='
WITH latest AS (SELECT entity_id, max(epoch) AS m FROM tle_history GROUP BY entity_id)
SELECT e.object_type,
       (e.decay_date IS NOT NULL)                                   AS decayed_per_satcat,
       count(*)                                                     AS entities,
       count(l.m)                                                   AS with_any_tle,
       count(*) FILTER (WHERE l.m > now() - interval '3 days' AND l.m < now() + interval '1 hour') AS fresh_3d
FROM entities e LEFT JOIN latest l ON l.entity_id = e.id
GROUP BY 1, 2 ORDER BY 1, 2;

\echo '=== Q2. On-orbit objects (no decay_date) WITHOUT any TLE: by type and 6-digit catalog number ==='
SELECT e.object_type, (e.norad_id > 99999) AS six_digit_id, count(*) AS entities
FROM entities e
WHERE e.decay_date IS NULL AND NOT EXISTS (SELECT 1 FROM tle_history t WHERE t.entity_id = e.id)
GROUP BY 1, 2 ORDER BY 3 DESC;

\echo '=== Q3. SATCAT operational status of objects that DO have a fresh TLE vs those that do not ==='
WITH latest AS (SELECT entity_id, max(epoch) AS m FROM tle_history GROUP BY entity_id)
SELECT coalesce(e.ops_status_code, '(null)') AS ops_status,
       count(*) FILTER (WHERE l.m > now() - interval '3 days') AS fresh_tle,
       count(*) FILTER (WHERE l.m IS NULL AND e.decay_date IS NULL) AS on_orbit_no_tle
FROM entities e LEFT JOIN latest l ON l.entity_id = e.id
GROUP BY 1 ORDER BY 2 DESC;

\echo '=== Q4. The malformed TLE row (length not 69) ==='
SELECT t.id, e.norad_id, e.name, length(t.line1) AS len1, length(t.line2) AS len2, t.source, t.fetched_at
FROM tle_history t JOIN entities e ON e.id = t.entity_id
WHERE length(t.line1) <> 69 OR length(t.line2) <> 69;

\echo '=== Q5. Ingestion activity by day (fetched_at): which days did ingestion actually run? ==='
SELECT fetched_at::date AS day, count(*) AS rows_inserted, count(DISTINCT entity_id) AS objects
FROM tle_history GROUP BY 1 ORDER BY 1 DESC LIMIT 60;

\echo '=== Q6. Sources, and age of a TLE when it was fetched (hours) ==='
SELECT source, count(*) AS rows, min(fetched_at) AS first_fetch, max(fetched_at) AS last_fetch,
       percentile_cont(ARRAY[0.5, 0.9, 0.99]) WITHIN GROUP (ORDER BY extract(epoch FROM fetched_at - epoch) / 3600) AS age_at_fetch_h_p50_p90_p99
FROM tle_history GROUP BY 1;

\echo '=== Q7. Alerts by rule x status (how much of the open pile is real?) ==='
SELECT rule, status, count(*) AS alerts FROM alerts GROUP BY 1, 2 ORDER BY 3 DESC;

\echo '=== Q8. conjunction_risk alerts by pair (docked / co-located objects would show as repeats) ==='
SELECT e1.name AS object_a, e2.name AS object_b, count(*) AS alerts,
       round(min(a.trigger_value)::numeric, 2) AS min_km, round(max(a.trigger_value)::numeric, 2) AS max_km, max(a.created_at) AS latest
FROM alerts a JOIN entities e1 ON e1.id = a.entity_id LEFT JOIN entities e2 ON e2.id = a.related_entity_id
WHERE a.rule = 'conjunction_risk' GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 15;

\echo '=== Q9. orbit_decay_anomaly alerts: perigee band and decay rate at the time of the alert ==='
SELECT CASE WHEN (detail ->> 'curr_perigee_km')::numeric < 200 THEN '1: <200 km'
            WHEN (detail ->> 'curr_perigee_km')::numeric < 300 THEN '2: 200-300 km'
            WHEN (detail ->> 'curr_perigee_km')::numeric < 400 THEN '3: 300-400 km'
            WHEN (detail ->> 'curr_perigee_km')::numeric < 600 THEN '4: 400-600 km'
            ELSE '5: >=600 km' END AS perigee_band,
       count(*) AS alerts, count(DISTINCT entity_id) AS objects,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY trigger_value))::numeric, 1) AS median_km_per_day,
       round((percentile_cont(0.9) WITHIN GROUP (ORDER BY trigger_value))::numeric, 1) AS p90_km_per_day,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY (detail ->> 'days_elapsed')::numeric))::numeric, 2) AS median_gap_days
FROM alerts WHERE rule = 'orbit_decay_anomaly' GROUP BY 1 ORDER BY 1;

\echo '=== Q10. maneuver_detected alerts by orbit class (GEO station-keeping is real; short-gap LEO changes are suspect) ==='
WITH lt AS (SELECT DISTINCT ON (entity_id) entity_id, perigee_km, apogee_km FROM tle_history ORDER BY entity_id, epoch DESC)
SELECT CASE WHEN lt.perigee_km > 34000 AND lt.apogee_km < 37000 THEN 'GEO' WHEN lt.apogee_km < 2000 THEN 'LEO' ELSE 'other' END AS orbit_class,
       count(*) AS alerts,
       round(avg((a.detail ->> 'days_elapsed')::numeric), 2) AS avg_gap_days,
       round(avg(abs((a.detail ->> 'curr_inc_deg')::numeric - (a.detail ->> 'prev_inc_deg')::numeric)), 4) AS avg_abs_inc_change_deg
FROM alerts a JOIN lt ON lt.entity_id = a.entity_id WHERE a.rule = 'maneuver_detected' GROUP BY 1 ORDER BY 2 DESC;

\echo '=== Q11. ISS last 40 TLEs: perigee/apogee/mean motion (reboost benchmark; the current detector only looks at inclination) ==='
SELECT t.epoch, round(t.perigee_km::numeric, 2) AS perigee_km, round(t.apogee_km::numeric, 2) AS apogee_km,
       round(t.mean_motion_rev_per_day::numeric, 6) AS rev_per_day, round(t.inclination_deg::numeric, 4) AS inc_deg
FROM tle_history t JOIN entities e ON e.id = t.entity_id WHERE e.norad_id = 25544 ORDER BY t.epoch DESC LIMIT 40;

\echo '=== Q12. Launches / subscriptions / users row counts (is the launch feed running at all?) ==='
SELECT (SELECT count(*) FROM launches) AS launches, (SELECT max(fetched_at) FROM launches) AS launches_last_fetch,
       (SELECT count(*) FROM launch_subscriptions) AS subscriptions, (SELECT count(*) FROM users) AS users,
       (SELECT count(*) FROM entities_v2) AS entities_v2_rows, (SELECT count(*) FROM launch_conjunctions) AS launch_conjunctions_rows;
