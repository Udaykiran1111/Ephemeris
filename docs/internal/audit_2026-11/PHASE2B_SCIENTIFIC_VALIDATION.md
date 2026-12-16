# Ephemeris Phase 2B — Live Scientific Validation

**Completed:** 2026-11-18  
**Database snapshot:** `2026-11-18T04:53:17.705784+00:00`  
**Scope:** Provided Trajectory V1 only. This report supersedes the earlier blocked-runtime version.

## Decision

**NO-GO for scientific screening deployment or numerical-accuracy claims.**

The database was reached safely and the live catalogue was inspected in one PostgreSQL `REPEATABLE READ`, `READ ONLY` transaction which was explicitly rolled back. The implementation now prevents several unsafe `CLEAR` results, but the live catalogue is stale, some stored TLEs do not propagate, no real customer-provided trajectory was stored, and closest approach has not been independently validated against a fine numerical reference.

No application server, ingestion, background job, migration, database write, configuration change, Docker resource change, or catalogue update was performed.

## 1. Runtime and transaction evidence

Docker was running under the user session, although the initial audit sandbox could not access the Docker named pipe. The difference was an execution-permission boundary, not proof that the database had been unavailable:

| Check | Actual result |
|---|---|
| Docker container | `ephemeris1-db`, `postgis/postgis:16-3.4`, Up |
| Published port | `0.0.0.0:5435->5432/tcp` |
| TCP probe to `127.0.0.1:5435` | Connected |
| Docker Windows service | `com.docker.service` reported stopped/manual while the already-running Linux container remained reachable |
| Database URL | Loaded through `backend.config`; it was never printed |
| Transaction isolation | `repeatable read` |
| Transaction read-only setting | `on` |
| End of session | Explicit `ROLLBACK`; connection closed |

The auditable helper is [phase2b_live_snapshot.py](phase2b_live_snapshot.py). It uses `asyncpg`, asks PostgreSQL to set `isolation="repeatable_read", readonly=True`, gathers metadata only, and always rolls back in `finally`. It does not print raw TLE lines, credentials, or `DATABASE_URL`.

## 2. Current catalogue snapshot

All values below came from the transaction timestamp above; they are not historical audit values.

| Measure | Actual value |
|---|---:|
| `entities` | 70,980 |
| `tle_history` rows | 619,450 |
| entities with a latest TLE | 18,841 |
| latest TLEs <= 1, 3, 7, or 14 days old | 0 for every threshold |
| latest TLEs > 14 days old | 18,841 |
| newest latest-TLE epoch | `2026-10-20T15:59:30.152552+00:00` |
| oldest latest-TLE epoch | `2026-07-14T18:40:12.955007+00:00` |
| age p50 / p75 / p95 / max (days) | 29.931818 / 30.408731 / 60.369349 / 126.425749 |
| future-dated latest TLEs | 0 |

### Current latest objects by classification

| Object type | Latest records | Fresh <= 14 days | Stale > 14 days |
|---|---:|---:|---:|
| `payload` | 16,101 | 0 | 16,101 |
| `debris` | 2,714 | 0 | 2,714 |
| `rocket_body` | 26 | 0 | 26 |

The V1 code's 14-day fail-closed limit therefore prevents a valid live `CLEAR` judgement for every currently selected latest TLE that is altitude-relevant to the supplied path. This is a data-quality conclusion, not a statement about the physical positions of these objects.

## 3. Real stored TLE propagation

Each latest TLE was parsed with `sgp4.api.Satrec.twoline2rv()` and evaluated at the transaction snapshot timestamp (`2026-11-18T04:53:17.705784+00:00`). No raw TLE lines are recorded here.

| Propagation state | Count |
|---|---:|
| Latest TLE records examined | 18,841 |
| TLE parse failures | 0 |
| SGP4 error code 0 | 18,485 |
| Non-zero SGP4 error | 356 |
| Error code 1 | 114 |
| Error code 4 | 2 |
| Error code 6 | 240 |

Representative affected records included TLE-history ID 540485 / NORAD 45360 (code 1), ID 601910 / NORAD 31436 (code 4), and ID 704437 / NORAD 47730 (code 6). These are propagation-status examples, not incident labels.

The guard added to the screening path treats partial propagation as `CANNOT_SCREEN`; it must not silently drop an object and return `CLEAR`.

### Real regime coverage samples

The following records are examples selected from the live data by computed perigee/apogee bands. All propagated at the transaction snapshot with error code 0. Their database and parsed TLE epochs agreed within normal microsecond representation differences.

| Regime | TLE history ID | NORAD | Name | Latest-TLE age (days) |
|---|---:|---:|---|---:|
| LEO | 729864 | 57731 | YAOGAN-39 01C | 29.478599 |
| LEO | 729861 | 44322 | RCM-1 | 29.489560 |
| LEO | 729857 | 37781 | HAIYANG-2A | 29.493109 |
| MEO | 718473 | 22195 | LAGEOS 2 | 29.638981 |
| MEO | 720724 | 55447 | APSTAR-6E SPS | 29.655861 |
| MEO | 718468 | 19751 | COSMOS 1989 (ETALON 1) | 29.659975 |
| GEO | 729860 | 43432 | COSMOS 2526 | 29.447905 |
| GEO | 729859 | 41882 | FENGYUN-4A | 29.448781 |
| GEO | 729863 | 55686 | ZHONGXING-26 | 29.464470 |

## 4. Reference-frame and propagation evidence

`backend.propagation.propagate_positions_vectorized()` parses TLEs with `Satrec.twoline2rv()`, converts UTC sample times to Julian dates with `jday()`, evaluates `SatrecArray.sgp4()`, and returns raw SGP4 state vectors in km and km/s. Despite legacy response keys named `eci_*`, those raw vectors are **TEME**, not generic ECI, GCRF/J2000, or ITRF/ECEF.

Provided Trajectory V1 now accepts only an explicit `reference_frame: "TEME"` contract. A customer vector must be compared at the same UTC instant in the same frame:

\[
\Delta \mathbf r(t) = \mathbf r_{customer,TEME}(t)-\mathbf r_{SGP4,TEME}(t),\quad
d(t)=\lVert\Delta \mathbf r(t)\rVert_2
\]

\[
\Delta \mathbf v(t) = \mathbf v_{customer,TEME}(t)-\mathbf v_{SGP4,TEME}(t),\quad
v_{rel}(t)=\lVert\Delta \mathbf v(t)\rVert_2
\]

For each NORAD object, the current implementation keeps the smallest **supplied-sample** distance. It does not yet solve a continuous-time minimum.

The installed `sgp4` package's published ISS reference example (NORAD 25544 at `2019-12-09T20:42:00Z`) was also checked. Direct `Satrec.sgp4()` gave TEME position `(-6088.922358183, -936.136748289, -2866.440877694)` km and velocity `(-1.525534277167, -5.538496625754, 5.068164791539)` km/s. The repository vectorized wrapper matched with maximum residual 0 km and 0 km/s. That is a wrapper-consistency check using the same SGP4 implementation, **not** an independent oracle or a test of live customer data.

Frame interpretation is supported by the [Python SGP4 documentation](https://pypi.org/project/sgp4/), [Vallado et al., Revisiting Spacetrack Report #3](https://celestrak.org/publications/AIAA/2006-6753/AIAA-2006-6753-Rev2.pdf), and [Vallado, SGP4 Orbit Determination](https://celestrak.org/publications/AIAA/2008-6770/AIAA-2008-6770.pdf).

## 5. Candidate launch-time shifting

### Scientific finding

An absolute customer TEME state history anchored at reference epoch \(t_0\) cannot be translated to another launch time \(t_L\) by changing only timestamps. It represents a different physical initial condition unless a validated trajectory family/repropagation model is supplied.

### Implemented fail-closed behaviour

`backend/plan/batch_runner.py` now returns `CANNOT_SCREEN` when a candidate time differs from `provided_trajectory.reference_epoch_utc`; it does not propagate, rank, or minute-rescan a physically unvalidated shifted copy. The UI states this limitation.

This keeps the hourly/minute workflow structurally available for a future valid trajectory family but means an absolute provided ephemeris currently supports only its matching reference launch time. It is a deliberate correctness restriction, not a launch-time optimizer.

## 6. Available real inputs and outcome testing

The database contains two legacy `launch_plans` and zero `launch_conjunctions`. Its `launch_plans` schema has only launch-site/target/vehicle/candidate-time fields; it has no customer trajectory, trajectory frame, samples, or immutable payload storage. Therefore there was **no real customer TEME trajectory** with which to run a legitimate live Provided Trajectory screening calculation.

| Required test | Status | Reason |
|---|---|---|
| Live `CLEAR` case | Not run | No real path; catalogue is wholly stale and fail-closed |
| Live `CLOSE_APPROACH` case | Not run | No real path; a synthetic collision case is prohibited |
| Live `CANNOT_SCREEN` from actual supplied path | Not run | No supplied path exists in persisted data |
| Code-path `CANNOT_SCREEN` guards | Pass offline | Missing, stale, future, partial, and shifted cases are unit-tested |
| Fine numerical closest-approach comparison | Not run | Requires an actual trajectory and a defined fine/reference interpolation method |

No result above is substituted with a fabricated trajectory or a historical database total.

## 7. Evidence-supported code changes made before this live retry

The validation work made small fail-closed changes; it did not alter anomaly detection, ingestion, the catalogue, or database schema:

1. `backend/plan/models.py`: strict TEME-only contract, UTC epoch and seconds-from-epoch convention, km/km/s vectors, finite/ordered/monotonic samples, first time zero, maximum 15-second gap, and basic physical bounds.
2. `backend/plan/trajectory.py`: preserves supplied temporal metadata rather than silently changing it.
3. `backend/plan/conjunction.py`: evaluates each supplied sample, keeps a per-NORAD sampled minimum, requires complete relevant propagation, rejects unreadable/future/stale TLEs using `MAX_SCREENABLE_TLE_AGE_DAYS = 14`, and exposes quality warnings.
4. `backend/plan/batch_runner.py`: prevents shifted-epoch screening/ranking and returns `CANNOT_SCREEN`.
5. `frontend/src/components/plan/NewMachineModal.tsx` and `frontend/src/components/LaunchPlanPanel.tsx`: disclose the reference-epoch restriction.
6. `backend/plan/test_provided_trajectory.py`: focused contract and fail-closed tests.

## 8. Tests actually run

```powershell
# From D:\Downloads\ephemeris1
.\venv\Scripts\python.exe -m unittest backend.plan.test_provided_trajectory -v
.\venv\Scripts\python.exe -m compileall -q backend\plan backend\routers\plan.py backend\propagation.py

# From D:\Downloads\ephemeris1\frontend
npm run build

# Live read-only audit; Docker was already running. No service was started.
.\venv\Scripts\python.exe arectretrue\phase2b_live_snapshot.py
```

The offline suite passed **14 tests**. Compilation succeeded. The frontend production build succeeded (Vite 5.4.21; 863 modules transformed). The live helper completed with the transaction evidence in section 1. No backend was started during this phase.

## 9. GO / NO-GO and exact blockers

**NO-GO.** Do not represent the current function as scientifically validated screening or as an operational clearance decision.

1. **Catalogue freshness:** 0/18,841 current latest TLEs meet the 14-day limit; authorization is needed before a later ingestion refresh.
2. **Propagation coverage:** 356 latest stored TLEs return non-zero SGP4 errors. The fail-closed code handles this, but the catalogue needs a data-quality remediation path outside this phase.
3. **No real provided trajectory:** there is no persisted customer path to test end-to-end against actual objects.
4. **No independent closest-approach numerical reference:** sampled minima need comparison with a separately defined fine-grid/interpolation method and an independently generated customer trajectory.
5. **No valid candidate-time trajectory family:** alternative launch times require a trajectory for each time or a validated physics model that regenerates it; timestamp shifting is prohibited.
6. **No independent SGP4 oracle for live cases:** direct and vectorized calls share the same library.

## 10. Safe next step

After explicit authorization: refresh the catalogue through the normal ingestion process, supply a real TEME trajectory anchored to its intended candidate time (with a documented interpolation/error model or sufficiently dense samples), and run the helper again in a read-only transaction. Then compare the supplied-sample closest approach with a documented fine numerical reference, record time/distance/relative-velocity residuals, and test only naturally supported `CLEAR`, `CLOSE_APPROACH`, and `CANNOT_SCREEN` cases. Do not infer physical collision risk or trajectory validity from these software checks alone.
