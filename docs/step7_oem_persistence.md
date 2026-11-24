# Step 7 — OEM upload, immutable trajectory storage, persisted screens

Date: 2026-11-24. **Migration 007 is NOT applied to live yet**: the live `psql` apply was refused by the
session's permission classifier (see "Live status"). Everything else is done and verified on scratch.

## Fixes first
- (a) Plan result: a sampled approach inside the 75 km gate is labelled **"Inside screening radius"** with
  the note "the radius is a screening gate for follow-up, not a collision threshold; no probability of
  collision is computed". The data keeps `CLOSE_APPROACH` / `CANNOT_SCREEN` / `CLEAR`.
- (b) Unresolved-list sticky header: every header cell painted opaque (`#17140e`, z-10).

## OEM parser/validator (`backend/plan/oem.py`)
CCSDS OEM KVN. Accepts only `CENTER_NAME = EARTH`, `REF_FRAME = TEME`, `TIME_SYSTEM = UTC`, one segment;
no frame conversion. Rejects with a reason: other frames (EME2000, ICRF, GCRF, ITRF…), other time systems,
multiple segments, missing/duplicate metadata, missing/unsupported `CCSDS_OEM_VERS`, malformed lines,
non-numeric or non-finite values, duplicate or decreasing epochs, gaps > 15 s, position outside
6,300–100,000 km, speed > 20 km/s, states outside START/STOP_TIME, files > 5 MB, > 10,000 states,
non-UTF-8 input. All problems are reported together (capped at 50), with line numbers. Ignored with a
note: COMMENT lines, covariance blocks, accelerations, unused keywords. CRLF/LF/CR handled; calendar and
day-of-year times. Output is a Provided Trajectory V1 (reference epoch = first state), so OEM and JSON go
through the same contract and the same screen.

## API (`backend/routers/plan.py`, `backend/plan/screen_store.py`)
- `POST /plan/oem/validate` — raw body; returns `{ok, errors, notes, sha256, summary, metadata}`. Stores nothing.
- `POST /plan/trajectories?format=oem|json` — raw body; validates (422 with the same reasons list), stores
  the exact bytes once per SHA-256 (`created: false` on re-upload).
- `POST /plan/screens {trajectory_sha256}` — screens the stored trajectory at its reference epoch and saves
  the result with the catalogue snapshot (latest successful normalize run id / finish time / newest epoch
  per feed, incl. the SATCAT decay-date run).
- `GET /plan/screens?limit=`, `GET /plan/screens/{id}` — read from the database (no process memory).
- Bodies are read with a streamed 5 MB cap (413 beyond); `created_by` from a valid bearer token if present.
- The earlier stateless `POST /plan/provided-trajectory/screen` is unchanged.

## Migration 007 (`db/migrations/007_plan_trajectories_and_screens.sql` + `.down.sql`)
Additive and idempotent (CREATE … IF NOT EXISTS, CREATE OR REPLACE function/trigger). No existing table changed.
- `plan_trajectories` (PK `sha256` hex check, source format, raw bytes, size check, TEME only, reference
  epoch, state count, normalized V1 JSON, metadata, created_at/by). Trigger
  `plan_trajectories_immutable()` rejects UPDATE, DELETE (row) and TRUNCATE (statement).
- `plan_screen_results` (id, trajectory_sha256 FK, verdict check, launch time, catalogue_snapshot,
  unresolved list + total, result JSON, screening model, created_at/by) + two indexes.
- Down script refuses while either table has rows.
- docker-compose mounts 007 for fresh volumes.

Discipline followed: (1) dry run on `ephemeris_scratch_freshinit_006` (applied, re-run idempotent);
(2) `ephemeris_scratch_006` (restored live copy): applied, re-run, `tools/db/verify_migration_007.py` —
UPDATE/DELETE/TRUNCATE rejected by the trigger, bad hash / non-TEME / unknown verdict rejected by checks,
screen read back through a new connection; down refused while rows exist; the script refuses a full
(writing) check against the live database name; (3) fresh pg_dump
`D:\Downloads\backups\ephemeris_pre007_20261124_184140.sql` (416,755,708 bytes, 16 `CREATE TABLE`,
"dump complete" trailer) and before-counts `counts_before_007.json`; (4) live apply — **refused by the
classifier; not run**.

## Live status
Live `schema_migrations` = 003…006; no 007 tables. Until 007 is applied, the Plan tab's OEM/JSON screening
(which now stores the trajectory and the result) fails on live; the saved-screens list shows empty.
To apply (owner):
```
docker exec -i ephemeris1-db psql -U ephemeris -d ephemeris -v ON_ERROR_STOP=1 < db/migrations/007_plan_trajectories_and_screens.sql
venv\Scripts\python.exe tools/db/verify_migration_007.py --db ephemeris --schema-only
```

## Copy relabel (Docs/Home)
- Docs: `maneuver_detected` is **experimental** — inclination change ≥ 0.1 deg/day between two element sets,
  not validated, RAAN not used, capped at Medium (threshold unchanged in `backend/anomaly.py`). Same list:
  removed "refreshed hourly" (manual staged pipeline), the retired `catalog_gap` rule (now one ingestion
  status), and the old "closer than 5 km" conjunction text (Critical < 1 km, High 1–5 km, screening only).
- Home: "Decay and close approaches, each tied to its trigger. Maneuver detection is experimental."

## Tests (207/207 offline; frontend build)
- `tests/test_oem.py` (15): valid file; CRLF + comments + covariance + accelerations; day-of-year times; other
  frames; other center/time systems; multiple segments; missing metadata/header/version; > 15 s gaps;
  decreasing and duplicate epochs; NaN/non-numeric/wrong column count; altitude and speed; outside
  START/STOP; size and state-count limits; binary/empty; all problems reported together.
- `tests/test_screen_store.py` (6): SHA-256 of raw bytes (CRLF ≠ LF); idempotent storage never overwrites;
  migration defines the UPDATE/DELETE and TRUNCATE triggers and drops/deletes nothing; JSON uses the same
  contract; persistence read back through a new connection; no module-level result state.
- `tests/test_closest_approach_crosscheck.py` (3): synthetic satellite + offset r(t) = s(t−tc)x̂ + dẑ with
  known minimum d at tc and relative speed s; screen result matches the formula and an independent sgp4 +
  vector computation; a minimum between samples is reported as the analytic sampled minimum; outside the
  gate → no encounter.
- Real-PostgreSQL behaviour: `tools/db/verify_migration_007.py` on scratch (above).

## Screenshots (`logs/screenshots/`, API pointed at `ephemeris_scratch_006` for that process only)
`7_oem_validation_errors.png`, `7_oem_upload_valid.png`, `7_oem_screen_saved.png`,
`7_saved_screen_after_restart.png` (+ `_unresolved`). Screen #3 (CANNOT_SCREEN, 122 unresolved — the scratch
copy predates today's SATCAT/debris refreshes) was saved, the API process was stopped and a new one
started, and #3 was retrieved from the database. Screen id 2 is a sequence gap from the verification
script's rejected insert.
