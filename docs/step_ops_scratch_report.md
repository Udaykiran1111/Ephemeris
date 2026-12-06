# Ops on scratch: alert monitors, VM sizing, disk and migration 012 (2026-12-06)

All measurements on `ephemeris_scratch_012`, restored from the read-only live dump
`D:/Downloads/backups/ephemeris_pre012_20261206T0612Z.sql` (819,073,943 bytes; 139,120,146 bytes gzip -6).
Live was only read (pg_dump); no live write, no live request, no schema change on live. The scratch API ran on
127.0.0.1:8020 only (launcher refuses any database but the scratch one; embedding model offline).
Host: laptop, Intel i5-1335U (12 logical CPUs), 16 GB, Windows 11; Postgres 16 in Docker (`ephemeris1-db`).

## 1. Alert monitors (ENABLE_BACKGROUND_JOBS=true, scratch only)

Run 06:14–06:25 UTC; stopped after both monitors completed one cycle (anomaly every 12 h after a 300 s delay,
conjunction every 6 h after 600 s). Live alerts checked before/after: 41,048 rows, max id 432321 (unchanged).

| Monitor | Ran | Runtime | Errors | Written | Excluded / suppressed |
|---|---|---|---|---|---|
| anomaly (decay + maneuver) | yes, 06:19:15 | 2.5 s | 0 | 353: `orbit_decay_anomaly` 27 high + 301 medium; `maneuver_detected` 25 medium | 7-day cooldown per object and rule (none hit: first run) |
| conjunction (59-object watchlist, 1,711 pairs) | yes, 06:24:15 | 2.1 s | 0 | 0 | 18 same-assembly pairs excluded (ISS 15, CSS 3); co-deployed: none in the watchlist (rule downgrades to medium, never suppresses) |

All 353 carry `severity_model = severity-v3`, status open, no `suppressed_reason`.

**Noise (anomaly).** 303 of 328 decay alerts are constellation payloads (Starlink, OneWeb, Kuiper, Qianfan,
Hulianwang Digui, Iridium: station-keeping or controlled deorbit); 289 compare two element sets less than 12 h
apart (e.g. 1.7 km perigee change over 8 h = 5.02 km/day, the threshold); 21 are on objects already marked
decayed; 46 have perigee < 300 km (the plausible real re-entries). 22 of 25 maneuver alerts are constellation
payloads. Estimated noise: about 90 %.

**Rate.** First cycle = 353 (the 14-day look-back with no prior alerts). With the 7-day cooldown the steady state is
roughly 353 / 7 ≈ 50 alerts/day, about 45 of them noise; conjunctions ≈ 0/day on the current watchlist. Not
measured over days: the scratch copy receives no new element sets.

**Boundary and labels.**
- Data scope: both read element sets only through `scoped(conn, SHARED)` (`__ELEMENTS__` → `tle_history_shared`);
  no owner-only view is referenced (code check; scratch holds 0 Space-Track rows, so it could not be exercised).
- No collision probability: 0 of 353 `detail` objects contain a probability field; conjunction severity is
  distance-based.
- Label "TLE-based screening, not operational": added at read time by `GET /alerts` (`backend/routers/alerts.py:94`)
  for conjunction/proximity alerts; maneuver alerts carry the experimental label. **Decay alerts carry no label**
  (gap). Nothing is stored in `detail`, so exports read through other paths may miss it.

**Separate process (proposal, not built).** Entry point `python -m backend.monitors --once [--anomaly|--conjunction]`
reusing `check_orbit_decay_and_maneuvers` / `check_conjunctions`, run by a systemd timer on the VM (Task
Scheduler on the laptop), like the ingestion tick; the API keeps `ENABLE_BACKGROUND_JOBS=false`. Kill switch:
`EPHEMERIS_MONITORS_ENABLED` in `backend/.env` read on every run, plus a DB flag row (as `ingestion_scheduler`,
would need a migration) for an immediate stop; a run writes a ledger line (start, end, written, excluded).
Before enabling: exclude constellation payloads (or require ≥ 24 h between element sets) from decay, skip
decayed objects, and label decay alerts.

**Footer/banner when on:** "Automated alerts on: TLE-based screening, not operational. Conjunctions every 6 h on a
59-object watchlist; decay every 12 h; maneuvers are an experimental heuristic. No collision probability.
Last run: <UTC time>."
