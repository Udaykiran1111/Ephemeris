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

## 2. Target VM: Oracle Always Free Arm, 2 OCPU / 12 GB, Postgres on the same VM

`backend.main` on scratch, `SEED_DEMO_DATA=false`, `ENABLE_BACKGROUND_JOBS=false`, engine limited with
`EPHEMERIS_PLAN_V2_WORKERS` = 1, then 2 (workers start with `OPENBLAS_NUM_THREADS=1`). Memory sampled every
~3 s from outside: API = working set / private bytes of the whole process tree (uvicorn + engine workers);
Postgres = `docker stats` of the container. **That container also serves live**, so its figure is an upper bound.
Sweep: `testpack/v2/v2_valid_550km_2h.json` (liftoff window widened to 6 h), window starting 2026-12-07 00:00Z.

| Request | 1 worker | 2 workers |
|---|---|---|
| `GET /entities/positions/compact` | 0.04–0.20 s, 113 KB gzip (293 KB raw) | 0.04–0.18 s |
| `GET /entities/positions/bulk?filter=active` | 0.76 s, 239 KB gzip (981 KB raw) | 0.70 s |
| `GET /catalog/counts` | 0.35 s | 0.52 s |
| V1 screen (`v1_valid_550km.json`, 61 points) | **85.0 s** | **82.0 s** (single process either way) |
| V2 sweep 1 h (76 blocks) | 30.4 s | 19.4 s |
| V2 sweep 4 h (256 blocks) | 85.1 s | 47.2 s |
| 3 concurrent 1 h sweeps | 1st 33.3 s; 2nd queued 32.8 s, done at 60.0 s; 3rd HTTP 409 at 3.9 s | 1st 20.8 s; 2nd queued 20.6 s, done at 37.9 s; 3rd 409 at 3.2 s |
| API tree memory: idle / peak / after load | 452 / 1,086 MB working set (1,175 MB private) / 999 MB | 474 / 1,201 MB (1,291 MB private) / 994 MB |
| Postgres container peak (incl. live) | 1,502 MB | 1,338 MB |

Queue behaviour as designed (one running + one queued; a third request is refused at once, nothing waits
unbounded); the engine pool stays resident after a sweep (≈ 1 GB tree). No errors in either API log.
V1 is slower than a 4-h sweep: its path rebuilds the catalogue objects for every sample (known since B4,
then 15–25 s with a smaller catalogue); it now scales with the 35k in-orbit objects.

**On the VM (estimate, not measured):** memory ≈ API 1.3 GB + Postgres 1.5 GB (+ 1 GB `shared_buffers`) + OS 0.5 GB
≈ 3–4 GB, well under 8 GB; CPU is the limit. Assuming an Ampere A1 core ≈ 1.5× slower than this laptop's
cores: 1-h sweep ≈ 30 s, 4-h ≈ 70 s with 2 workers; the V1 test file ≈ 125 s.

**Recommended public limits**
- `EPHEMERIS_PLAN_V2_WORKERS=2`; hard stop `EPHEMERIS_PLAN_V2_MAX_SWEEP_S=300` (unchanged).
- Sweep window ≤ 4 h (the existing public default); stated time "≤ 90 s per sweep".
- Concurrency 1 running + queue of 1 (as built); stated wait "≤ one sweep (≈ 90 s)"; a third request gets 409.
- Per user: 1 job at a time, ≤ 6 sweeps/hour, ≤ 30/day (not built: needs a small counter on `plan_sweep_runs`).
- V1: concurrency 1 on public (constant `V1_CONCURRENCY = 2` today), ≤ 120 points, and fix the per-sample
  rebuild before opening V1 publicly; until then state "V1 screens can take up to 3 minutes".
- Postgres: `shared_buffers = 1GB`, `effective_cache_size = 4GB`, `work_mem = 16MB`; the whole DB (≈ 1 GB) fits in cache.

## 3. Disk: size, growth, 200 GB block volume, migration 012

**Now:** live 1,088 MB (`pg_database_size`; scratch restore 989 MB, the rest is bloat). `tle_history` 919 MB of it
(828 MB heap+TOAST, 91 MB indexes) for 1,018,309 element sets (380,344 OMM, 637,965 legacy TLE). Dump 819 MB plain,
139 MB gzip; it was 503 MB on 2026-11-27, i.e. +35 MB/day.

**Ingestion (ledger, successful normalize runs since 2026-11-27):** `active` 35 runs, 7,354 rows inserted per run;
debris groups 74–1,157 per run (daily); `planet` 11; the 15 launch feeds 272 per run (45 runs) ≈ 1.4k rows/day.
Observed total over the last 10 days: 310,057 rows = **31k rows/day** (laptop, with gaps and the 12-03 outage).
An always-on VM runs `active` up to 8×/day; new epochs are bounded by what CelesTrak publishes, so the upper
estimate is ≈ 60k rows/day (includes the republished duplicate sets, docs/internal/iss_duplicate_element_sets.md).

**Cost per OMM row:** 1,246 B (row + TOAST) + ≈ 93 B indexes ≈ 1.34 KB. `raw_payload` is 545 B of it and is
byte-identical to `omm` in all 380,344 OMM rows; nothing reads it.

| | Without 012 | With 012 |
|---|---|---|
| New OMM row (measured on scratch through `write_validated`) | 1,243 B | 699 B (−44 %) |
| Indexes on `tle_history` | 95.2 MB (4) | 63.0 MB (3): −32 MB at once |
| Growth at 31k rows/day | ≈ 1.25 GB/month | ≈ 0.70 GB/month |
| Growth at 60k rows/day (always-on upper) | ≈ 2.4 GB/month | ≈ 1.4 GB/month |
| 200 GB block volume full after (DB only, upper rate) | ≈ 7 years | ≈ 12 years |

Existing copies (≈ 207 MB) are not reclaimed: 012 changes no row. A gzip dump is ≈ 13 % of the DB, so seven daily
dumps kept on the same volume take about as much as the DB itself: with them, ≈ 3.5 years without 012 and ≈ 6 with it.
**Verdict:** disk is not the constraint either way; 012 is still worth applying because it nearly halves growth,
dump size and restore time and keeps more of the table in the VM's RAM, at no data risk. Not urgent.

**012 as written** (`db/migrations/012_storage_trims.sql`, `.down.sql`): `raw_payload` DROP NOT NULL (with a
column comment) and DROP INDEX `idx_tle_entity_epoch` (duplicate of the unique `(entity_id, epoch)` index, which
the planner already uses backwards: "Index Only Scan Backward using tle_history_entity_id_epoch_key", 1.3 ms).
Refuses if already applied or if the unique index is missing. The pipeline (`normalize_omm.raw_payload_for_omm`,
also used by `spacetrack_gp`) writes NULL only once the column is nullable, so the same code is correct before and
after 012. Down: copies `omm` back into the NULL rows (the bytes the column always held), restores NOT NULL and the
index.

**Scratch test** (`ephemeris_scratch_012`): before 1,037,906,403 B DB / 963,207,168 B table / 95,166,464 B indexes,
4 indexes, NOT NULL → after up 1,005,760,995 / 931,061,760 / 63,021,056, 3 indexes, nullable, schema_migrations 012;
re-applying refused; down → exactly the before sizes; re-up → the after sizes. Insert before 012 keeps the copy;
after 012 writes NULL with `omm` intact; down with a committed post-012 row refilled it (1 row) and left 0 NULLs and
0 mismatches. Not applied to live. Applying on live: fresh dump first (standing rule 4), then
`docker exec -i ephemeris1-db psql -U ephemeris -d ephemeris -v ON_ERROR_STOP=1 < db/migrations/012_storage_trims.sql`.
