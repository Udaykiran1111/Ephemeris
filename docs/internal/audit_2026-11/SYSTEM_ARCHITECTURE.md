# EPHEMERIS system architecture

## 1. Product name and system purpose

**EPHEMERIS** is a full-stack space situational-awareness prototype. Its intended pillars are:

1. **SENSE** — retrieve orbital catalog data and propagate tracked objects.
2. **FUSE** — turn catalog changes and proximity patterns into reviewable alerts/cases and retrieve relevant historical material.
3. **PLAN** — screen a customer launch trajectory against the available catalog and rank launch-time candidates.

The source currently implements parts of all three. The PLAN implementation is presently centered on vehicle/ascent simulation, with an optional raw state-vector JSON input; it is not yet an OEM-first corridor-screening service.

## 2. Actual component map: name, location, and function

| Component | Principal files | Function today |
|---|---|---|
| API application | `backend/main.py` | Starts FastAPI, pool lifecycle, optional background loops, and all routers. |
| Database access | `backend/db.py`, `backend/config.py` | Builds an `asyncpg` pool from `DATABASE_URL`; falls back to an empty `DummyPool` if never initialized. |
| Database schema | `db/schema.sql` | PostgreSQL/PostGIS tables for entities, TLE history, alerts, cases, reports, users, audit records, launches and subscriptions. |
| CelesTrak intake | `ingestion/celestrak_client.py`, `ingestion/main.py` | Fetches named CelesTrak TLE groups and cycles through them every configured period. |
| Normalization | `ingestion/normalize.py` | Parses TLE-derived elements, upserts NORAD entities, appends TLE history, applies name heuristics, and can apply SATCAT classifications. |
| Propagation | `backend/propagation.py` | Wraps `sgp4.Satrec`; produces position/velocity and a vectorized bulk position result. |
| Anomaly engine | `backend/anomaly.py` | Compares the two latest TLEs for inclination-rate and perigee-decay alerts; detects catalog gaps. |
| Conjunction monitor | `backend/conjunction.py` | Checks a small watchlist on a 5-minute grid over 24 h and creates conjunction/co-orbital alerts. |
| Fuse/cases | `backend/routers/correlate.py`, `backend/routers/cases.py`, `backend/conjunction.py` | Associates alerts/cases; a qualifying Plan event may create a PLAN-FUSE case. |
| RAG assistant | `backend/assistant.py`, `backend/rag.py`, `backend/routers/assistant.py` | Runs limited declarative DB queries plus Chroma retrieval; uses an offline fallback when no LLM key exists. |
| Plan models | `backend/plan/models.py` | Pydantic contract for missions, trajectories, matches, batch output, machines, jobs and PDFs. |
| Plan trajectory builder | `backend/plan/trajectory.py`, `backend/plan/physics.py` | Simulates a 3-DOF multistage ascent for reference/custom vehicles, or accepts JSON state vectors. |
| Plan screen engine | `backend/plan/conjunction.py` | Fetches latest TLE per entity, culls by altitude, propagates objects, computes sampled geometric separation/relative velocity and applies heuristic margins. |
| Candidate scanners | `backend/plan/batch_runner.py`, `backend/plan/best_hour.py`, `backend/plan/window_scorer.py` | Runs 8–32 configured candidates plus a fixed 24-hour, hourly scan. |
| Plan state and jobs | `backend/plan/history_store.py`, `backend/plan/job_tracker.py`, `backend/routers/plan.py` | Holds machines, run results, and background-job status in process memory. |
| Plan reports | `backend/plan/pdf_report.py` | Builds PDF machine and plan reports from completed in-memory results. |
| Frontend | `frontend/src` | React/Vite UI, globe/dashboard, alerts/cases, assistant, and Plan “New Machine” workflow. |

## 3. Verified current data flow

```text
CelesTrak TLE text                 CelesTrak SATCAT JSON
        |                                   |
        v                                   v
celestrak_client.fetch_group       satcat_bulk / batch_upsert_satcat_records
        |                                   |
        +---------------> normalize.py <---+
                               |
                               v
               entities + tle_history in PostgreSQL/PostGIS
                               |
                +--------------+-----------------+
                |              |                 |
                v              v                 v
       propagation.py     anomaly.py      Plan catalog query
       live positions     alerts/cases    latest TLE per entity
                |              |                 |
                +--------------+------------> FastAPI routers
                                                   |
                                                   v
                                             React/Vite frontend
```

The API lifespan in `backend/main.py` initializes the pool, optionally starts four loops (ingestion, anomaly, conjunction, SATCAT refresh), and preloads the RAG model. Those loops are enabled unless `ENABLE_BACKGROUND_JOBS` is explicitly false. Starting the application can therefore alter the database and create network traffic; do not treat a local API start as read-only.

## 4. SENSE: catalog, TLE history, and positions

### Intake and persistence

`ingestion/main.py` requests the groups `stations`, `starlink`, `last-30-days`, several debris groups, `science`, `geostationary`, and `active`. `normalize.py` parses each TLE with `elements_from_tle`, upserts the entity by NORAD ID, and inserts a history record if that entity/epoch pair is absent. The bulk path uses PostgreSQL COPY and falls back to `executemany` on a unique-key race.

Object type initially comes from the object name (payload / rocket body / debris / unknown); SATCAT is the intended authoritative override. The group list overlaps, so duplicate avoidance matters and is implemented at `(entity_id, epoch)`, not by raw TLE checksum/line content.

### Propagation and display

`propagate_position()` passes a TLE and UTC time to `Satrec.sgp4()` and returns km and km/s. `propagate_positions_vectorized()` uses `SatrecArray` and backs `/entities/positions/bulk`; that endpoint has a two-minute in-memory result cache.

**Frame caveat:** SGP4 emits TEME vectors. The application calls them ECI, and the conversion/altitude routine is a simple GMST rotation plus spherical latitude/radius. This must be corrected or explicitly constrained before using coordinates for scientific screening or OEM frame transformation.

## 5. FUSE: detection, evidence, and intelligence

### Detection functions

`check_orbit_decay_and_maneuvers()` in `backend/anomaly.py` compares only the newest two TLE records in a 14-day view. It creates:

* `maneuver_detected` when absolute inclination change is at least **0.1 degree/day**;
* `orbit_decay_anomaly` when perigee decrease is at least **5 km/day**, excluding one stated high-drop outlier condition;
* one alert per entity/rule inside a seven-day cooldown.

`check_catalog_gaps()` flags entities with a recent history that lack a new TLE for three days. `backend/conjunction.py` samples pairs at five-minute steps for 24 hours, but the scheduled watchlist is only stations plus the 50 most recently seen payloads—not the whole catalog.

### Evidence links and assistant

Alerts may be linked to analyst cases. A close Plan encounter with a recent anomaly can create an escalated case. The assistant exposes a bounded set of declarative lookup tools (entity, alert, open case, RAG search), which prevents user-provided SQL execution. However, its offline fallback contains hard-coded historical narrative text; this needs a strict evidence-only fallback to honor its own provenance promise.

## 6. Current PLAN behavior

```text
Plan UI “New Machine”
        |
        +-- Reference vehicle -> 3-DOF simulated trajectory
        +-- Custom stages     -> 3-DOF simulated trajectory
        +-- Provided JSON     -> caller's pos/vel points copied into timeline
                                      |
                                      v
                         latest TLE catalog from DB
                                      |
                                      v
                    altitude prefilter + sampled SGP4 comparison
                                      |
                                      v
             ranked batch / 24 hourly scan / in-memory PDF report
```

The supplied path is an array of `{t_sec, pos_eci_km, vel_eci_kms}`. It has no file upload, CCSDS OEM parser, declared frame, time-system, unit verification, coverage check, ordering validation, duplicate timestamp check, or interpolation contract. The Plan frontend still presents **Reference Vehicle**, **Custom Vehicle**, and **Provided Trajectory** as equal primary modes.

The current “machine,” run history, and job tracker are dictionaries inside the API process. Restarting or scaling the service loses them. Although `backend/migrations/create_plan_tables.py` declares `launch_plans` and `launch_conjunctions`, static search found no active writer/reader path using those tables.

## 7. Intended trustworthy OEM-first PLAN design

The system should be reorganized around a supplied mission ephemeris—not a vehicle selector.

```text
Customer OEM + launch-window request
              |
              v
1. OEM validation gateway
   - version, metadata, UTC/time system, declared frame, units
   - monotonic epochs, duplicates, gaps, coverage, signatures/checksums if supplied
              |
              v
2. Canonical trajectory store
   - immutable original file + parsed state vectors + validation findings
   - canonical time scale and documented transform to one comparison frame
              |
              v
3. Catalog snapshot service
   - named snapshot ID; latest accepted TLE per object; ages, parse failures,
     coverage statistics and source timestamps recorded with every run
              |
              v
4. Screening engine
   - broad-phase conservative culling
   - dense/adaptive sampling
   - bracket and minimize every candidate approach between samples
   - record miss distance, TCA, relative velocity, source TLE and quality flags
              |
              v
5. Window orchestrator
   - screen only candidates supported by an ephemeris or an explicitly documented
     time-shift transformation; mark all other candidates CANNOT_SCREEN
   - coarse ranking -> minute candidates -> encounter refinement
              |
              v
6. Immutable result/report
   - verdict: CLEAR_IN_AVAILABLE_CATALOG | CLOSE_APPROACH | CANNOT_SCREEN
   - reproducible inputs, algorithm version, tolerances, catalog snapshot, warnings
```

### Required invariant for every screen

Every state vector compared must have: (a) a timestamp on a documented time scale; (b) declared source and target reference frame; (c) declared length and velocity units; (d) a traceable transform if it was transformed; and (e) a catalog snapshot ID. A “clear” result must mean only: **no qualifying encounter was found in that snapshot at that sampling/refinement resolution**. It must never mean safe, collision-free, certified, or operational COLA.

## 8. Recommended API boundaries

* `POST /plan/oem/validate` — validates without starting a screen; returns structured warnings/errors.
* `POST /plan/trajectories` — stores an immutable validated OEM revision and returns its ID.
* `POST /plan/screens` — accepts trajectory revision, catalog policy/snapshot, candidate window, and resolution policy.
* `GET /plan/screens/{id}` — persisted status/results, safe across API restarts.
* `GET /plan/screens/{id}/report` — builds an evidence-bound report from persisted inputs/results.

Separate the asynchronous job table/state from request-scoped connections. Workers should acquire their own pooled connection, transactionally persist progress and terminal status, support idempotency keys, and make cancellation/retry behavior explicit.

## 9. Scientific boundaries

Public TLE + SGP4 supports geometric public-catalog screening. It does not by itself provide operational covariance, probability of collision, all tracked objects, classified objects, range-safety exclusions, launch authorization, or certified launch collision avoidance. These exclusions belong in UI copy, API verdict definitions, exported reports, and user documentation.
