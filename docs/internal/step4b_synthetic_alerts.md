# Step 4b — Co-orbital stale downgrade (severity-v3) and synthetic alerts

Date: 2026-11-24 (Asia/Kolkata).

## Finding: the IMAGE / KUIPER-00502 "3.42 km" alerts were synthetic
Alerts 396844, 396846, 396847, 396848, 396849 were **not produced by the conjunction monitor**. They were
inserted into the live database on 2026-08-14 (10:44, 10:45, 11:10 UTC) by
`docs/internal/archive/tmp_2026/DESTRUCTIVE_do_not_run/test_forced_correlation.py` (last edited 11:08:50 UTC).

Evidence:
- The script hard-codes `trigger_value = 3.42`, `threshold_value = 5.0`, `closest_approach_time = now()`;
  these five are the only alerts with 3.42, and their closest-approach time equals `created_at` to the ms
  (the monitor looks 24 h ahead).
- Entity A = the object with the latest `maneuver_detected` alert (KUIPER-00502, alert 396636);
  entity B = `SELECT id FROM entities WHERE object_type='payload' AND id != $1 LIMIT 1` (no ORDER BY;
  returned IMAGE then, NAVSTAR 49 today).
- Stored co-orbital note equals the script's text, not the monitor's.
- Physically impossible: IMAGE perigee ≈ 1,390 km > KUIPER-00502 apogee ≈ 642 km; re-propagation gives
  ≥ ~11,800 km over 24 h.
- Ingestion is not at fault: every stored element set matches its entity's NORAD number.

Alert 396850 (`maneuver_detected` on IMAGE, note "Deduplication test maneuver") came from the companion
`test_deduplication.py` the same day. A scan for other test signatures found nothing further.

## Actions (live, after approval)
1. Dump `D:\Downloads\backups\ephemeris_pre005_20261124T0603Z.sql` — 404,845,521 B, 16 CREATE TABLE,
   "dump complete" trailer, sha256 e9cd4ae1…f183a. Live confirmed unchanged since Step 4 beforehand.
2. Migration 005: `alerts_suppressed_reason_check` gains `synthetic_test_data` (constraint only).
3. `005_data_suppress_synthetic_alerts.sql`: the 6 alerts → `suppressed_reason = 'synthetic_test_data'`;
   signature guard passed; rule/value/detail/status/severity byte-identical; none closed or deleted.
4. Re-rate to `severity-v3` (co-orbital alerts get the > 3 d stale-data downgrade): only change
   co_orbital_proximity high → medium (2). All 41,048 alerts on v3; default view **48** (all decay HIGH).
   Log: `logs/snapshots/severity_v3_rerate_live.txt` (gitignored).

## Safeguards added
- The backfill/re-rate tool preserves suppression reasons it does not derive itself (e.g.
  `synthetic_test_data`); verified on scratch by forcing a recompute, and by a unit test.
- `docker-compose.yml` now mounts 004 and 005 for fresh volumes (004 had been missing); full fresh-init
  order verified on a new database.
