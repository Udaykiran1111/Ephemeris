# Ephemeris — End-to-End Engineering Handoff and Knowledge Graph

**Written:** 2026-11-18 (Asia/Kolkata)  
**Workspace:** `D:\Downloads\ephemeris1`  
**Purpose:** the durable, human- and AI-readable stopping point for this workspace. It joins the baseline audit, maneuver-detector work, Machine/Provided-Trajectory implementation, and live Phase 2B validation without overwriting the source reports.

## 0. Read this first: exact current stop point

The project has a working **Provided Trajectory V1 code path** and focused offline tests, but it is **not scientifically validated for operational screening**.

The immediate work has stopped after a live, non-mutating PostgreSQL snapshot. The Phase 2B decision is **NO-GO** because:

1. Every current latest catalogue TLE was older than the V1 14-day freshness limit.
2. 356 of 18,841 latest stored TLEs returned a non-zero SGP4 propagation code at the live snapshot.
3. No real customer-provided TEME trajectory was persisted, so a genuine end-to-end screen and fine closest-approach comparison were not possible.
4. A single absolute TEME ephemeris cannot validly be time-shifted to represent alternative launch times. The code now rejects that case with `CANNOT_SCREEN`.
5. Sampled minimum distance has no independent continuous-time numerical validation yet.

The authoritative current live evidence is [PHASE2B_SCIENTIFIC_VALIDATION.md](PHASE2B_SCIENTIFIC_VALIDATION.md). Do not treat an earlier report's historical totals as current database state.

## 1. Project purpose and truth boundaries

Ephemeris is a web application for orbital-catalogue visibility, alerts, cases, and launch/Machine planning. It has a PostgreSQL/PostGIS catalogue, CelesTrak-oriented ingestion, SGP4 propagation, a FastAPI backend, and a React frontend.

The product contains two scientifically distinct domains. They must not be conflated:

| Domain | Current capability | What it does **not** prove |
|---|---|---|
| Maneuver detector | A two-point, inclination-change-rate heuristic that creates `maneuver_detected` alerts and now records future input provenance. | A physical maneuver, its cause, precision/recall, or a false-positive rate. |
| Machine / Provided Trajectory | Compares customer-supplied, explicit TEME state samples against SGP4/TLE catalogue states and returns data-quality-aware outcomes. | Operational clearance, collision probability, a continuous closest approach, or scientifically validated accuracy. |

Terminology used in this handoff:

- **Verified in this continuation** means directly read, tested, or queried on 2026-11-18.
- **Historical report evidence** means an earlier phase report preserved it; it was not rerun here.
- **Proposed** means intentionally not implemented or not authorized.
- **Unknown** is a valid evidence state. Public silence, a detector alert, or a TLE delta are never physical-event labels.

## 2. System knowledge graph

```mermaid
flowchart LR
  ext[CelesTrak / external catalogue sources]
  ingest[Ingestion and normalization\nnot run in current validation]
  db[(PostgreSQL/PostGIS\nentities + tle_history + alerts + plans)]
  prop[SGP4 propagation\nraw output: TEME]
  anomaly[Maneuver inclination-rate heuristic]
  alerts[Alerts / Cases API]
  machine[Machine / Plan API]
  ui[React frontend]
  customer[Customer TEME trajectory\nreference epoch + samples]
  reports[Audit and validation reports\narectretrue/]

  ext --> ingest --> db
  db --> prop
  db --> anomaly --> alerts --> ui
  customer --> machine
  db --> machine
  prop --> machine --> ui
  anomaly --> reports
  machine --> reports
```

### Database relationships relevant to current work

```text
entities (one catalogue object; NORAD ID, name, object type)
   └── tle_history (many immutable-ish historical TLE records)
         ├── epoch, raw line1/line2, source/fetch metadata
         └── derived mean elements used by the anomaly heuristic

alerts (one alert record)
   └── JSONB detail
         ├── legacy maneuver fields
         └── new detail.provenance for future maneuver alerts
               ├── previous/current tle_history IDs and hashes
               ├── calculation/configuration/run data
               └── stable comparison key

launch_plans (legacy stored plan metadata; 2 live rows)
launch_conjunctions (legacy encounter rows; 0 live rows)
   └── no persisted customer trajectory samples or frame metadata
```

## 3. Runtime architecture and responsibility map

| Area | Key files/components | Responsibility and present status |
|---|---|---|
| Configuration / DB | `backend/config.py`, `backend/db.py` | Loads normal application settings including `DATABASE_URL`; credentials are never printed in audit helpers. |
| FastAPI lifecycle | `backend/main.py` | Includes routers and has startup behavior. Historical baseline found missing `ENABLE_BACKGROUND_JOBS` defaults to enabled and seed startup can remove `delete_result.txt`; do not casually start it. |
| Catalogue propagation | `backend/propagation.py` | Wraps Python SGP4. Legacy response names say `eci_*`, but raw SGP4 output is TEME. |
| Maneuver detector | `backend/anomaly.py`, `backend/maneuver_provenance.py` | Selects TLE pairs; computes absolute inclination-rate signal; keeps existing `>= 0.1 deg/day` behavior; adds future alert provenance without a schema migration. |
| Plan/Machine API | `backend/routers/plan.py` | Existing endpoints create Machines, launch batch runs, show status/history/best-hour, and produce reports. Background execution exists in normal API use; it was not launched in validation. |
| Trajectory contract | `backend/plan/models.py`, `backend/plan/trajectory.py` | Defines and validates `provided_trajectory`; preserves supplied time/state metadata. |
| Screening | `backend/plan/conjunction.py`, `backend/plan/batch_runner.py` | Propagates catalogue TLEs, compares states, enforces stale/missing/partial data guards, and creates candidate outcomes. |
| Candidate/ranking support | `backend/plan/best_hour.py`, `mission.py`, `physics.py`, `weather.py`, `window_scorer.py`, `launch_sites.py` | Existing plan support. Provided Trajectory deliberately does not claim vehicle delta-V or generated trajectory optimization. |
| Transient job/run state | `backend/plan/job_tracker.py`, `history_store.py` | Process-local job/history behavior; not durable cross-process operational workflow. |
| Reports | `backend/plan/pdf_report.py` | Renders Plan/Machine documents. Test coverage includes an unscreenable Provided-Trajectory report path. |
| Machine frontend | `frontend/src/components/plan/` and API integration | Provides Machine configuration, run progress, results, best-hour/history/playback, and trajectory visualization surfaces. |

## 4. Provided Trajectory V1: implemented behavior

### 4.1 Canonical input contract

The required semantic contract is below. Legacy individual sample keys remain `pos_eci_km` and `vel_eci_kms` for compatibility, but their meanings come from the enclosing `reference_frame`, not their names.

```json
{
  "reference_frame": "TEME",
  "reference_epoch_utc": "<UTC ISO-8601 with Z>",
  "time_convention": "seconds_since_reference_epoch",
  "position_units": "km",
  "velocity_units": "km/s",
  "points": [
    {"t_sec": 0, "pos_eci_km": ["x", "y", "z"], "vel_eci_kms": ["vx", "vy", "vz"]}
  ]
}
```

Validation currently rejects unspecified/non-TEME frames, naive/non-UTC epochs, missing/non-finite/malformed vectors, a first timestamp other than zero, duplicate/non-monotonic timestamps, gaps above 15 seconds, position magnitude outside 6,300–100,000 km, and speed above 20 km/s. It does not alter a customer vector.

### 4.2 Screening mechanics and mathematics

At each customer-supplied time sample, both customer and catalogue state must be expressed at the same UTC instant in TEME:

\[
\Delta \mathbf r = \mathbf r_{customer,TEME} - \mathbf r_{SGP4,TEME},\qquad
d = \lVert\Delta \mathbf r\rVert_2
\]

\[
\Delta \mathbf v = \mathbf v_{customer,TEME} - \mathbf v_{SGP4,TEME},\qquad
v_{rel}=\lVert\Delta \mathbf v\rVert_2
\]

For each NORAD ID, the engine keeps that object's lowest **sampled** miss distance, along with closest sample time and relative velocity. It preserves NORAD IDs for frontend encounter display. This is not a continuous-time optimization between samples.

### 4.3 Current outcome contract

| Outcome | Meaning |
|---|---|
| `CLEAR` | Catalogue data was screenable and no altitude-relevant object fell within the active radius at a supplied sample. It is not a physical clearance. |
| `CLOSE_APPROACH` | A screenable object did fall within the active radius at a supplied sample. It is not a collision prediction. |
| `CANNOT_SCREEN` | Missing/incomplete catalogue, propagation problem, stale/future TLE, or a candidate time not supported by the supplied ephemeris. It must never be represented as clear. |

For a clear result the code requires complete altitude-relevant propagation for all supplied samples and TLEs no older than 14 days at the screening-window end. `MAX_SCREENABLE_TLE_AGE_DAYS = 14` is a fail-closed data-quality guard, not a scientific precision model.

### 4.4 Candidate-launch-time restriction — intentionally implemented

The UI initially supported hourly sweep and minute-level rescan. A physical correction was required: a trajectory defined as absolute TEME states at reference epoch `t0` cannot represent a new launch time `tL` merely by moving its timestamps. That would change the physical initial condition without repropagation.

`backend/plan/batch_runner.py` now returns `CANNOT_SCREEN` for a candidate whose time differs from `provided_trajectory.reference_epoch_utc`; it does not fabricate a shifted trajectory, rank it, or minute-rescan it. A future genuine sweep requires either:

1. A validated trajectory model parameterized by launch time, or
2. One separately generated TEME ephemeris per candidate time.

The current UI communicates this constraint. Reference Vehicle and Custom Vehicle code remains present but is parked behind `VITE_ENABLE_LEGACY_TRAJECTORY_TIERS=true`; it was not deleted.

## 5. Phase history and evidence ledger

| Phase | Work completed | Primary evidence | Status / implication |
|---|---|---|---|
| Initial architecture/scientific audit | Mapped system, scientific claims, hygiene and test evidence. Created `arectretrue/`. | [README](README.md), [SYSTEM_ARCHITECTURE](SYSTEM_ARCHITECTURE.md), [AUDIT_REPORT](AUDIT_REPORT.md), [TEST_EVIDENCE](TEST_EVIDENCE.md), [REPOSITORY_HYGIENE_REPORT](REPOSITORY_HYGIENE_REPORT.md) | Historical baseline: prototype useful, not operationally ready. |
| Phase 1 baseline | Preserved reports/user files; inspected absent Git state, Docker/DB restrictions, startup risks, and `tmp/`; added a safe baseline runner. | [PHASE1_BASELINE_REPORT](PHASE1_BASELINE_REPORT.md), `Run-Phase1Baseline.ps1` | Original Git metadata was not recoverable. Do not initialize a new repo without a secret-safe staging review. |
| Maneuver audit Phase 1B | Live read-only alert/TLE reconstruction and data-quality assessment. | [MANEUVER_DETECTION_AUDIT_RUNTIME](MANEUVER_DETECTION_AUDIT_RUNTIME.md) | Historical 2026-10-17 snapshot: 75 alerts / 65 objects; arithmetic consistency only, not maneuver truth. |
| Maneuver Phase 2 | Analysed the 0.1 deg/day inclination-rate rule, proposed label/provenance protocol. | [MANEUVER_DETECTOR_PHASE2](MANEUVER_DETECTOR_PHASE2.md) | Heuristic not scientifically defensible as attribution. |
| Maneuver Phase 3 | Built immutable offline C1–C8/C10 TLE-pair fixture; C9 retained as unrecoverable provenance case. | [MANEUVER_DETECTOR_PHASE3](MANEUVER_DETECTOR_PHASE3.md), `phase3_offline/` | Six offline tests passed; all event labels remain `unknown`. |
| Maneuver Phase 4A | Implemented minimal, backwards-compatible future alert provenance in existing JSONB `detail`; no schema migration. | [MANEUVER_DETECTOR_PHASE4A](MANEUVER_DETECTOR_PHASE4A.md), `backend/maneuver_provenance.py` | Eight provenance tests passed. Cooldown/dedup behavior intentionally unchanged. |
| Maneuver Phase 4B | Researched agency/operator evidence for a small pilot event register. | [MANEUVER_DETECTOR_PHASE4B](MANEUVER_DETECTOR_PHASE4B.md) | Feasible provenance/evidence pilot, not performance scoring; zero defensible non-maneuver controls. |
| Machine V1 | Made Provided Trajectory the primary workflow, parked legacy tiers, integrated input validation, catalogue screening, frontend display, and reports. | [MACHINE_PROVIDED_TRAJECTORY_V1](MACHINE_PROVIDED_TRAJECTORY_V1.md) | Code/build level complete; scientific validation remained required. |
| Phase 2B, current | Frame audit, offline guard tests, live `READ ONLY` catalogue snapshot, no runtime service start. | [PHASE2B_SCIENTIFIC_VALIDATION](PHASE2B_SCIENTIFIC_VALIDATION.md), `phase2b_live_snapshot.py` | **NO-GO** pending fresh data, real customer path, and independent numerical validation. |

## 6. Detailed edit ledger

This repository has no `.git` directory or recoverable original Git metadata. Therefore a machine-verified full diff/history cannot be reconstructed. The following is the explicit, report-backed ledger of work known to have been created or edited; do not assume it includes unrecorded user edits.

### 6.1 Maneuver-detector work

| File | Change | Safety / compatibility outcome |
|---|---|---|
| `backend/anomaly.py` | Captures selected future TLE pair IDs, raw hashes/source/fetch metadata, exact arithmetic/configuration/run context in nested alert provenance. | Threshold, pair selection, inclusive comparison, seven-day cooldown, and alert classification unchanged. |
| `backend/maneuver_provenance.py` | New deterministic SHA-256 hashing/canonical JSON/configuration digest/comparison key/completeness helpers. | No migration; source revision only recorded if deployment injects `EPHEMERIS_SOURCE_REVISION`. |
| `arectretrue/phase3_offline/maneuver_pair_fixtures.json` | Frozen retrospective raw TLE fixture for C1–C8/C10 and explicit C9 exception. | Retrospective pairs are not assumed to be original detector inputs. |
| `arectretrue/phase3_offline/offline_validation.py` | Dependency-free calculation/checksum/provenance helpers. | Offline only. |
| `arectretrue/phase3_offline/test_offline_validation.py` | Six fixture regression tests. | No DB/network. |
| `arectretrue/phase4a_offline/test_maneuver_provenance.py` | Eight focused provenance tests including real detector coroutine with fake connection. | No DB/network. |
| `arectretrue/MANEUVER_DETECTOR_PHASE3.md` | Recovery and evidence-limit report. | Documents `unknown` labels. |
| `arectretrue/MANEUVER_DETECTOR_PHASE4A.md` | Provenance implementation/rollout report. | No schema/migration. |
| `arectretrue/MANEUVER_DETECTOR_PHASE4B.md` | Source-linked public evidence research. | No code/DB change. |

### 6.2 Machine / Provided Trajectory work

| File | Change | Present behavior |
|---|---|---|
| `backend/plan/models.py` | Added strict Provided-Trajectory envelope and validation. | TEME-only, UTC explicit epoch, seconds-since-epoch, km/km/s, bounded/sorted samples. |
| `backend/plan/trajectory.py` | Preserves supplied states and source temporal metadata. | No silent trajectory adjustment. |
| `backend/plan/conjunction.py` | Uses every supplied sample, keeps one sampled minimum per NORAD, adds stale/future/partial-propagation quality gates. | Failure path is `CANNOT_SCREEN`, not false `CLEAR`. |
| `backend/plan/batch_runner.py` | Applies Provided-Trajectory candidate handling. | Rejects nonmatching candidate/reference times instead of time-shifting absolute ephemerides. |
| `backend/plan/test_provided_trajectory.py` | Added 14 focused offline tests. | Contract, closest sampled object, and fail-closed guards covered. |
| `frontend/src/components/plan/NewMachineModal.tsx` | Presents Provided Trajectory as primary selection and feature-flags legacy tiers. | Warns about matching reference-epoch requirement. |
| `frontend/src/components/LaunchPlanPanel.tsx` | Surfaces the screenability limitation in results/launch flow. | Does not promise valid shifted sweeps. |
| `frontend/src/components/plan/PlanResultsPanel.tsx`, `BestHourPanel.tsx`, `BatchRunningOverlay.tsx`, `MachineHistoryRail.tsx`, `PlanPlaybackModal.tsx`, `TrajectoryOverlayChart.tsx` | Existing/updated machine result, progress, ranking, history, playback and trajectory display surfaces. | Treat displayed results as sampled screening evidence only. |
| `backend/routers/plan.py` | Existing Machine API used by V1; inspected for job/run behavior. | No runtime server was started in Phase 2B. |
| `backend/plan/history_store.py`, `job_tracker.py`, `pdf_report.py` | Existing run history/tracker/report paths, exercised offline where relevant. | Run/history state is process-local. |
| `arectretrue/MACHINE_PROVIDED_TRAJECTORY_V1.md` | V1 interface/science limitation report. | Primary design record for this module. |

### 6.3 Current-continuation artifacts

| File | Change in the current continuation | State impact |
|---|---|---|
| `arectretrue/phase2b_live_snapshot.py` | New auditable live-inspection helper. Opens PostgreSQL only as `REPEATABLE READ`/`READ ONLY`, queries metadata, rolls back. | Read-only; does not reveal DSN/raw TLE lines. |
| `arectretrue/PHASE2B_SCIENTIFIC_VALIDATION.md` | Replaced earlier Docker-blocked report with actual 2026-11-18 live snapshot and decision. | Documentation only. |
| `arectretrue/ephemrisreport.md` | This comprehensive handoff. | Documentation only. |

No database record, schema, migration, `.env`, Docker container/volume, ingestion input, or background process was changed in the live Phase 2B retry.

## 7. Tests and reproducibility evidence

| Command | Result | Boundary |
|---|---|---|
| `.\venv\Scripts\python.exe -m unittest backend.plan.test_provided_trajectory -v` | **14 passed** | Offline implementation/guard tests, not live orbital accuracy. |
| `.\venv\Scripts\python.exe -m compileall -q backend\plan backend\routers\plan.py backend\propagation.py` | Pass | Syntax/bytecode compilation only. |
| `npm run build` in `frontend` | Pass; Vite 5.4.21, 863 modules transformed | Frontend build only; not physical/cross-browser validation. |
| `.\venv\Scripts\python.exe -m unittest discover -s arectretrue\phase3_offline -p 'test_*.py' -v` | **6 passed** (historical report) | Frozen arithmetic/TLE checksum/pair grouping. |
| `.\venv\Scripts\python.exe -m unittest discover -s arectretrue\phase4a_offline -p 'test_*.py' -v` | **8 passed** (historical report) | Future detector provenance behavior. |
| `.\venv\Scripts\python.exe arectretrue\phase2b_live_snapshot.py` | Completed live snapshot | Database read only; explicit rollback; no Provided path available. |

Do not run unknown scripts under `tmp/` as a test suite. The baseline classified 59 Python files that look like tests: 38 have static signals for DB/network/process/delete interactions, 21 need compatibility review. They are preserved as evidence, not passing tests.

## 8. Live Phase 2B data snapshot (actual, 2026-11-18)

The exact commands/results are retained in the Phase 2B report. The essential database evidence is reproduced here so the stop point is unmistakable:

| Item | Result |
|---|---:|
| Transaction | PostgreSQL `repeatable read`, `transaction_read_only = on`, then rollback |
| Snapshot UTC | `2026-11-18T04:53:17.705784+00:00` |
| `entities` / `tle_history` rows | 70,980 / 619,450 |
| Latest TLEs | 18,841 |
| Latest TLEs <=14 days old | 0 |
| Latest TLEs >14 days old | 18,841 |
| Age p50 / p75 / p95 / max | 29.931818 / 30.408731 / 60.369349 / 126.425749 days |
| Latest TLE parse failures | 0 |
| SGP4 error 0 / nonzero | 18,485 / 356 |
| SGP4 nonzero code counts | code 1: 114; code 4: 2; code 6: 240 |
| Legacy `launch_plans` / `launch_conjunctions` | 2 / 0 |
| Persisted customer state samples | None found |

Live propagation sampled usable records across LEO, MEO and GEO. The repository vectorized wrapper produced zero residual versus direct `Satrec.sgp4()` for those samples, but both calls use the same SGP4 package. It is wrapper consistency, not independent scientific verification.

## 9. Safety and operational constraints still active

1. **No original Git repository exists.** Historical Phase 1 search found no `.git`, remote pointer, or recoverable metadata. Before version control is created, make an external backup, add a narrow secret-safe `.gitignore`, inspect selected staging, and never stage `.env` or use `git add -A` as the first action.
2. **Do not restart/reset Docker or recreate volumes.** Docker is now reachable but all current DB work must remain read-only unless user explicitly authorizes a state change.
3. **Do not start FastAPI casually.** Set process-local `ENABLE_BACKGROUND_JOBS=false` and `SEED_DEMO_DATA=false`, check startup effects, and do not run ingestion/background loops merely to test the screen.
4. **Do not run migrations or seed scripts.** No machine validation requires them.
5. **Do not run `tmp/` scripts without one-by-one safety classification.** Preserve them.
6. **Do not use a detector alert or raw TLE difference as a maneuver label.** Existing historical pairs stay `unknown` without independent evidence.
7. **Do not turn stale/missing/failed catalogue data into `CLEAR`.** The V1 guard is a correctness constraint.
8. **Do not re-enable shifted absolute-trajectory screening.** It is physically invalid without a validated launch-time model.

## 10. Next agent / engineer: exact safe execution order

```mermaid
flowchart TD
  A[Start from this report + Phase2B] --> B{Authority to refresh catalogue?}
  B -- No --> C[Keep NO-GO; no scientific screen claims]
  B -- Yes --> D[Use normal ingestion only after separate approval; preserve volumes]
  D --> E[Repeat read-only snapshot and record TLE freshness/propagation coverage]
  E --> F{Real TEME customer path and time model available?}
  F -- No --> G[Do not fabricate trajectory or CLOSE_APPROACH case]
  F -- Yes --> H[Run offline/live read-only screen at matching reference epoch]
  H --> I[Define independent fine-reference CA method and compare sampled residuals]
  I --> J{Fresh/complete catalogue and acceptable documented residuals?}
  J -- No --> K[CANNOT_SCREEN / remain NO-GO]
  J -- Yes --> L[Seek separate review before any operational or numerical-accuracy claim]
```

### Ordered actions

1. **Read first:** this file, [PHASE2B_SCIENTIFIC_VALIDATION.md](PHASE2B_SCIENTIFIC_VALIDATION.md), [MACHINE_PROVIDED_TRAJECTORY_V1.md](MACHINE_PROVIDED_TRAJECTORY_V1.md), and [MANEUVER_DETECTOR_PHASE4A.md](MANEUVER_DETECTOR_PHASE4A.md).
2. **Do not make code changes for Phase 2B without new evidence.** Current code protects against the evidence found.
3. **Obtain explicit authorization** before using normal ingestion to refresh TLEs. Do not reset or recreate the database/container to solve staleness.
4. After an authorized refresh, use `phase2b_live_snapshot.py` in a `REPEATABLE READ, READ ONLY` transaction to capture new counts, freshness and SGP4 status.
5. Obtain an actual, immutable customer TEME trajectory with a UTC reference epoch, time convention, units, and enough samples (or a documented interpolation/error model). It must correspond to the intended screen time; do not synthesize one.
6. Define a separate fine/reference closest-approach method before using it: sample interval, interpolant/propagator, tolerance, search bounds, and what error is acceptable. Compare time of closest approach, miss distance, and relative velocity with the V1 sampled result.
7. Test `CLEAR`, `CLOSE_APPROACH`, and `CANNOT_SCREEN` only where naturally supported by fresh real data and the customer path. Never fabricate collision or clearance cases.
8. For maneuver work, deploy/review the Phase 4A provenance code only under normal release control. Build a governed label corpus before changing the 0.1 deg/day heuristic or reporting metrics.
9. When user approves source-control setup, follow the Phase 1 secret-safe procedure and create an initial reviewable local baseline before more extensive development.

## 11. Questions that still need product/scientific decisions

| Decision | Why it is required | Default safe position |
|---|---|---|
| Acceptable TLE freshness and object coverage | 14 days is a current engineering guard, not an operational quality guarantee. | `CANNOT_SCREEN` when stale/incomplete. |
| Customer trajectory continuity model | Samples do not define continuous path behaviour between times. | Report sampled closest approach only. |
| Launch-time family model | Absolute state data does not create alternatives. | Reject shifted candidate times. |
| Independent numerical oracle | Same-library wrapper equality does not establish propagation accuracy. | Do not claim numerical accuracy. |
| Screening radius / risk language | A geometric sampled miss distance is not collision probability. | Avoid safety/clearance language. |
| Maneuver labels/control corpus | Detector outputs cannot label themselves; absence of public report is not a negative. | Retain `unknown`; no metrics. |
| Historical comparison-key dedup policy | Phase 4A deliberately preserved the seven-day cooldown. | Do not add a unique constraint/suppression rule without a separate design. |

## 12. Source report index

These reports are preserved and should not be replaced by summaries:

- [Architecture and codebase audit](SYSTEM_ARCHITECTURE.md)
- [Audit findings and repair order](AUDIT_REPORT.md)
- [Test evidence](TEST_EVIDENCE.md)
- [Repository hygiene / no-delete evidence](REPOSITORY_HYGIENE_REPORT.md)
- [Protected baseline and Git/Docker plan](PHASE1_BASELINE_REPORT.md)
- [Maneuver static audit](MANEUVER_DETECTION_AUDIT.md)
- [Maneuver runtime evidence](MANEUVER_DETECTION_AUDIT_RUNTIME.md)
- [Maneuver validation design](MANEUVER_DETECTOR_PHASE2.md)
- [Maneuver offline fixture](MANEUVER_DETECTOR_PHASE3.md)
- [Maneuver future provenance implementation](MANEUVER_DETECTOR_PHASE4A.md)
- [Independent maneuver evidence research](MANEUVER_DETECTOR_PHASE4B.md)
- [Provided Trajectory V1 design and limitations](MACHINE_PROVIDED_TRAJECTORY_V1.md)
- [Current live Phase 2B validation](PHASE2B_SCIENTIFIC_VALIDATION.md)

## 13. Final state declaration

The source tree and reports are preserved. The only new current-phase code artifact is a read-only database inspection helper; the only current-phase modifications are reports and validation-oriented safeguards previously described. There has been **no** database mutation, schema migration, Docker-volume recreation, ingestion run, seed action, background job, backend service launch, raw-secret disclosure, or destructive cleanup in this continuation.

The precise handoff is: **Provided Trajectory V1 is code/build-verified and fail-closed for known invalid data conditions; it is not yet scientifically or operationally validated. Remain NO-GO until fresh catalogue data, a real path, and independent closest-approach validation exist.**
