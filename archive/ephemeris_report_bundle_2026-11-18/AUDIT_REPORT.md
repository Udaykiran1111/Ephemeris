# EPHEMERIS independent baseline audit report

**Audit mode:** read-only source review and safe local checks

**Audit date:** 18 October 2026 (Asia/Kolkata)

**Scope:** current workspace at `D:\Downloads\ephemeris1`; no production behavior was modified.

## 1. Executive summary

EPHEMERIS contains real building blocks: CelesTrak fetch logic, NORAD-keyed storage, TLE history, `sgp4` propagation, PostgreSQL/PostGIS schema, FastAPI routing, React/Vite UI, alert/case workflows, and PDF reporting. The code is therefore more than a static mock.

It is nevertheless **not scientifically or operationally credible as the requested customer-trajectory launch-corridor product yet**. The decisive gaps are absent CCSDS OEM ingestion/validation, undefined or mismatched coordinate-frame semantics, no encounter refinement between samples, no explicit unscreenable verdict, nonpersistent Plan jobs/results, and a UI/workflow still anchored in simulated vehicle selection. Runtime database evidence could not be obtained because Docker Desktop was unavailable.

No overall “scientific accuracy percentage” is assigned. The evidence supports a narrow claim: one SGP4 wrapper call exactly matched a direct call to the installed library for the same input. It does not support accuracy claims for data freshness, geodesy, frame transformations, maneuver detection, conjunction screening, or launch safety.

## 2. Baseline and constraints

| Item | Observed state |
|---|---|
| Git baseline | `git status` reports this workspace is not a Git repository. Branch, tracked/untracked status and pre-existing modification attribution are unavailable. |
| Docker/database | Docker CLI cannot connect to Docker Desktop Linux engine. PostgreSQL/PostGIS was not running/verified. |
| Existing processes | No relevant `python`, `uvicorn`, `node` or Docker process was observed at inspection. |
| Configuration | `.env` exists but its values were not read or printed. Both backend and ingestion require `DATABASE_URL`. |
| Tests | No project pytest runner is installed/configured. The frontend exposes only `dev`, `build`, and `preview`. |
| Data safety | No ingestion, database mutation, migration, destructive utility, or feed refresh was run. |

## 3. Component verdict table

| Component | Verdict | Evidence and scope |
|---|---|---|
| Repository baseline | PARTIAL | Files inventoried, but no Git metadata. |
| PostgreSQL/PostGIS schema | PARTIAL | Static `db/schema.sql` reviewed; no live schema/query confirmation. |
| TLE ingestion | PARTIAL | Real fetch/parse/upsert paths exist; no live feed or DB execution. |
| Catalog classification | PARTIAL | Heuristic classification plus SATCAT override code exists; data quality not measured. |
| SGP4 wrapper | PASS (narrow) | Wrapper matches direct installed-library call at one fixed input/time. |
| Frame/geodetic conversion | FAIL | TEME output is labeled ECI and geodetic conversion is an unvalidated spherical/GMST approximation. |
| Live position API | PARTIAL | Static route/cache/propgation path present; no live API/DB test. |
| Maneuver/decay detection | PARTIAL | Deterministic thresholds/queries exist; no labelled performance validation. |
| Catalog-gap detection | PARTIAL | Code exists; database age/history distribution unavailable. |
| Scheduled conjunction monitor | PARTIAL | Code exists; only a bounded watchlist and coarse 5-minute samples. |
| Fuse/case correlation | PARTIAL | DB linkage and Plan escalation paths exist; no integration result. |
| RAG assistant | PARTIAL | Bounded query tools exist; offline fallback makes unsupported historical assertions. |
| OEM ingestion/validation | FAIL | No `OEM`/`CCSDS` implementation or upload route was found. |
| Plan trajectory screen | FAIL | Uses raw JSON/simulation; incomplete validation and no true between-sample minimum refinement. |
| Launch-window safety semantics | FAIL | No `CANNOT_SCREEN` state; empty catalog can be presented as zero conjunctions. |
| Plan persistence | FAIL | Jobs/machines/results are process-local dictionaries; DB plan tables are unused. |
| Background job connection lifetime | PARTIAL | Plan router acquires a pool in the task rather than passes a request `Depends` connection; real pool integration was not runnable. |
| Frontend build | PASS | Production TypeScript/Vite build succeeded. |
| API/frontend integration | NOT TESTABLE | Required live DB/API was unavailable. |
| Repository cleanup | PARTIAL | Inventory completed; no deletion because ownership/status cannot be established. |

## 4. Verified architecture and actual routes

`backend/main.py` registers entity, alert, auth, case, correlation, report, assistant, launch, look-angle, public, subscription, Plan, and mission routers. `backend/routers/entities.py` serves catalog summaries, bulk positions, object details/history/orbit detail; `backend/routers/plan.py` exposes machine creation, asynchronous batch start/status, fixed best-hour scan, historical run access, and PDF exports.

The API lifespan launches asynchronous ingestion, anomaly, conjunction and SATCAT loops by default. This makes `uvicorn backend.main:app` a state-changing operation unless `ENABLE_BACKGROUND_JOBS=false` is set. In addition, `seed_ops.prune_and_seed_db()` is invoked during lifespan; its behavior is gated by `SEED_DEMO_DATA`, but a runtime audit must inspect the actual safe configuration before startup.

## 5. Database and ingestion assessment

### What the static implementation does

The Compose file declares PostGIS 16 on local port 5435 and initializes the schema from `db/schema.sql`. `ingestion/main.py` requests ten CelesTrak groups. `ingestion/normalize.py`:

1. uses `elements_from_tle()` to derive elements;
2. creates/updates `entities` by `norad_id`;
3. checks the existing `(entity_id, epoch)` pair;
4. bulk-copies new rows to `tle_history`;
5. records source, raw input, TLE-derived elements, and fetch timestamp.

SATCAT can supply authoritative type labels, whereas the default path relies on name tokens. The group overlap means the data model must be measured for duplicate epochs/near-duplicate TLEs during a live audit.

### Database metrics not asserted

No total entity count, active payload count, valid/malformed TLE count, latest epoch, observation-age distribution, duplicate NORAD count, history depth, failed ingestion count, or displayed-vs-stored count is reported here. All require the unavailable database.

### Read-only SQL for the next runtime audit

```sql
-- Catalog and classification counts
SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY object_type;

-- Latest TLE age and usable rows
SELECT count(*) AS rows,
       max(epoch) AS latest_epoch,
       percentile_cont(ARRAY[0.5,0.95]) WITHIN GROUP
         (ORDER BY extract(epoch FROM now() - epoch)/86400.0) AS age_days_p50_p95
FROM tle_history;

-- Duplicate NORAD identifiers should be impossible if the constraint exists
SELECT norad_id, count(*) FROM entities GROUP BY norad_id HAVING count(*) > 1;

-- Duplicate history epochs
SELECT entity_id, epoch, count(*) FROM tle_history
GROUP BY entity_id, epoch HAVING count(*) > 1;

-- History coverage per object
SELECT e.norad_id, e.name, count(t.*) AS history_points,
       min(t.epoch) AS first_epoch, max(t.epoch) AS last_epoch
FROM entities e LEFT JOIN tle_history t ON t.entity_id=e.id
GROUP BY e.id, e.norad_id, e.name ORDER BY history_points;
```

Use the repository's `backend/db_health_check.py` first; it is explicitly designed as a read-only health tool. Save the live output alongside this report rather than replacing it.

## 6. Orbital mechanics assessment

### Confirmed implementation facts

* `backend/propagation.py` uses `sgp4.api.Satrec.twoline2rv` and `sat.sgp4` rather than a handwritten propagator.
* Units returned by SGP4 are km and km/s and are retained as such in the wrapper.
* TLE-derived semimajor axis, apogee and perigee use `MU_EARTH = 398600.4418 km^3/s^2` and a 6378.137 km Earth radius.
* The vectorized path uses `SatrecArray`.
* The isolated wrapper test matched the direct installed library exactly (see [TEST_EVIDENCE.md](TEST_EVIDENCE.md)).

### Confirmed scientific defect: frame/geodesy semantics

SGP4’s native position/velocity output is TEME. The code calls the output `position_km` “ECI,” stores fields as `eci_*`, and states “ECI to geodetic.” A GMST angle is then subtracted from inertial longitude and latitude is calculated from a spherical `atan2(z, sqrt(x²+y²))`; altitude is radial distance minus a single Earth radius.

This is not a documented, verified TEME-to-ITRF/WGS-84 conversion or an ellipsoidal geodetic conversion. The semantic mismatch is material whenever a supplied ephemeris is in GCRF/ICRF/J2000/ITRF, when ground-track accuracy matters, or when comparing frame-dependent vectors. The implementation must declare its native frame and use a tested astrometry/frame transformation chain.

### Validation status

The installed dependency's 45 unit tests pass. This is useful confidence in the package installation, but not independent validation of the application’s coordinates. Add official Vallado test vectors, input epochs, expected position/velocity and exact tolerances to a project-owned scientific test suite. Do not compare current/fresh ISS positions with a historical TLE or label the difference propagation error.

## 7. Anomaly and conjunction assessment

### Maneuvers and decay

`backend/anomaly.py` uses the newest two TLEs within 14 days. It ignores RAAN deliberately, alerts on inclination rate >=0.1 deg/day and perigee decay >=5 km/day, and maintains seven-day cooldowns. That is an explicit deterministic heuristic—not an empirically calibrated maneuver detector. It creates no residual-based fit, change-point model, covariance treatment, ground-truth link, or evaluation dataset. Therefore precision/recall/FPR/FNR are **unavailable**.

The threshold comments themselves do not establish validation. Build a versioned labelled set with documented maneuvers, ordinary station keeping, re-entries, stale-TLE cases, reordered/duplicate samples, and intentionally no-event controls before claiming detection performance.

### Scheduled conjunction checks

The global monitor is more limited than a full catalog screen: it selects stations plus 50 most-recent payloads, steps pairs on a five-minute grid over 24 hours, and alerts below 5 km. It does not refine the time of closest approach between samples. It should be described as a bounded advisory proximity monitor, not catalog-wide conjunction assessment.

## 8. PLAN: actual versus required direction

### Actual behavior

The frontend `NewMachineModal.tsx` makes the user choose **Reference Vehicle**, **Custom Vehicle**, or **Provided Trajectory**. `backend/plan/trajectory.py` favors `provided_trajectory` if given; otherwise it simulates an ascent. Provided data are pasted JSON vectors, not a file/standard. The raw input does not declare OEM version/frame/time system/units and no validation checks ensure sorted epochs, non-duplicate epochs, gaps, launch-window coverage, supported frame, or interpolation criteria.

The screen engine samples trajectory points based on `enumerate(... ) % sample_interval_sec`, which means “15 seconds” actually means every 15th *point*, not every 15 seconds. A customer-provided variable-time ephemeris therefore has an unpredictable temporal sampling interval. It does not bracket/refine a local minimum between points.

The screen gets a fresh/latest TLE per entity, altitude-prefilters it, propagates it to sampled timestamps, computes Euclidean distance and relative speed, and compares distance to a base 50 km threshold expanded by a heuristic TLE-age factor and trajectory-source factor. It labels risks by 5/15/50 km geometric bands. The code correctly comments that the age factor is not from a published accuracy study, but it is still used as an operational decision margin.

The `best_hour` scanner executes exactly 24 hourly points. It does not rescan the best candidates at minute resolution. `batch_runner` shifts the same supplied vector sequence to each candidate time; it does not establish whether this means an inertially translated timing assumption, a ground-track-preserving Earth-rotation transformation, or a separately valid mission ephemeris. This must be made explicit and validated per mission.

### Defects relative to required Plan behavior

* There is no OEM parser, no OEM upload endpoint, and no OEM metadata/validation record.
* There is no `CANNOT_SCREEN` verdict. An empty catalog produces a report with zero objects/matches; downstream wording can treat that as clear.
* No temporal interpolation/minimizer makes a sampled distance the true minimum.
* No catalog snapshot ID, TLE epoch/age distribution, failed-propagation inventory, or resolution specification is stored with each final result.
* The product foregrounds a simulated Falcon/reference/custom vehicle path, contrary to an OEM-first customer workflow.
* Results, jobs and “machines” are stored in in-process dictionaries (`history_store.py`, `job_tracker.py`) and vanish on restart. The database migration for plan tables is not integrated into this flow.

## 9. API, frontend, async and evidence findings

The router starts a Plan background job with `asyncio.create_task` and passes the pool—not a route-scoped acquired connection—into the task. This is an improvement over the common request-connection lifetime bug; it is **not verified** until run with a real `asyncpg` pool, job, polling request and unrelated request.

No durable job progress, retry, cancellation, idempotency or cross-process coordination exists. PDF export draws from the same in-memory history. The frontend build passes, but the final JavaScript asset is large enough for Vite’s >500 kB minified warning. That is a performance observation, not a functional defect.

`backend/assistant.py` constrains database tools, which is good. Its `_ask_mock` fallback, however, contains fixed statements about historical events while presenting itself as an intelligence assistant. Retrieval failure must result in “not found/unavailable,” not an asserted narrative, unless citations from an actual stored record accompany it.

The unauthenticated public `POST /public/delete-mock` route is destructive to database records. It was not called. Protect it behind authentication/authorization or remove it from deployed routing after a proper change-control review.

## 10. Prioritized defect register

| Priority | Finding | Evidence | Impact | Required remediation |
|---|---|---|---|---|
| P0 | No CCSDS OEM pipeline | No `OEM`/`CCSDS` source result; UI accepts JSON textarea | Cannot fulfill customer-trajectory product safely | Implement strict OEM parser/validator, immutable source storage and explicit unsupported-frame rejection. |
| P0 | No unscreenable outcome | Empty catalog returns 0 scanned/0 matches | Absence of data may be displayed as clear | Add `CANNOT_SCREEN`, coverage policy and UI/report warnings; never rank it clear. |
| P0 | Frame semantics incorrect/undefined | SGP4 TEME treated/labeled ECI; spherical conversion | Invalid geometry/ground tracks and unsafe OEM comparisons | Establish canonical frame/time standard with tested transforms and frame-labelled APIs. |
| P0 | Between-sample encounters can be missed | Index-based sampling; no refinement | False negatives and incorrect closest approach | Time-based adaptive sampling, bracket/minimize TCA, bound numerical error. |
| P1 | Plan state is not durable | `history_store.py` / `job_tracker.py` use dicts; plan tables unused | Results/reports vanish; no reproducibility | Persist input, catalog snapshot, jobs, runs, matches and terminal state transactionally. |
| P1 | Primary Plan UX is simulation-first | Reference/custom vehicle tabs and simulator paths | Conflicts with approved OEM direction; false precision risk | Make OEM the primary/required path; archive simulator as explicit legacy/research mode. |
| P1 | Heuristic TLE/confidence margins | Code says non-published heuristic; factors drive threshold | Can be mistaken for calibrated uncertainty | Present as configurable advisory margin or validate/calibrate with defensible data. |
| P1 | Global conjunction monitor has limited coverage | 50 recent payloads + stations; 5-min steps | Misses most catalog and short encounters | State scope in UI/reports; redesign catalog-wide candidate generation/refinement. |
| P1 | Offline assistant has unsupported fallback assertions | `_ask_mock` hard-codes event narrative | Evidence/provenance breach | Remove hard-coded factual answers or attach retrieval sources. |
| P1 | Public destructive route | `/public/delete-mock` has POST handler | Unauthorized data loss risk | Authenticate/remove; test authorization. |
| P2 | Formal project test suite missing | pytest absent; tests scattered under `tmp` | Weak regression protection and audit repeatability | Curate `tests/`, runner/config, fixtures, CI gates. |
| P2 | Debug/log output in source root | background/ingestion code writes mutable logs | Pollutes workspace and mixes evidence/runtime logs | Use configured log destination and rotation; separate audit artifacts. |

## 11. Staged repair plan

### Stage 0 — protect the baseline

Keep this folder, obtain/restore Git metadata, capture a read-only DB report, and move no files until path ownership is assessed. Disable state-changing background jobs during test API startup.

### Stage 1 — scientific contract first

Define supported frames/time systems, canonical units, validity policies, data-age policy, result/verdict vocabulary, and safety disclaimers. Add Vallado vectors and independent transform references before modifying screening thresholds.

### Stage 2 — OEM-first data model and API

Implement a rejecting (not guessing) OEM parser/validator. Persist original input/hash, parsed segments, frame/time metadata, validation report, coverage and catalog snapshot. Make simulated vehicle paths separate legacy functionality.

### Stage 3 — robust screening

Implement conservative broad-phase candidate generation, time-based adaptive sampling, bracketed TCA minimization, relative velocity at TCA, missing-data accounting, deterministic thresholds, and explicit `CLEAR_IN_AVAILABLE_CATALOG`, `CLOSE_APPROACH`, and `CANNOT_SCREEN` results.

### Stage 4 — durability and integration

Persist workers/jobs/results, add polling/cancel/retry/idempotency semantics, generate reports solely from stored evidence, and run real pool concurrency tests. Verify frontend empty, stale, error and unscreenable states.

### Stage 5 — detection evaluation and hygiene

Build labelled maneuver/decay/gap test sets. Measure what can be measured; label unknowns. Consolidate tests only after coverage mapping and approved archival/deletion.

## 12. Final limitations statement

The present code can support exploratory visualization and prototype analysis with public TLEs. It must not be marketed or interpreted as operational launch collision avoidance, certified launch safety, a probability-of-collision service, or complete conjunction coverage. Before any such claim, frame correctness, authoritative trajectory input, data coverage, screening numerical guarantees, persistence, and independent validation must be demonstrated with reproducible evidence.
