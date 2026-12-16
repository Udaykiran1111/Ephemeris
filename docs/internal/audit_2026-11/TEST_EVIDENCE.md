# Executed test evidence

All commands below were run from `D:\Downloads\ephemeris1` on 18 October 2026 unless another working directory is stated. No database writes, ingestion, migrations, cleanup, or external-feed requests were run.

| Check | Command | Result | Meaning |
|---|---|---|---|
| Python syntax compilation | `venv\Scripts\python.exe -m compileall -q backend ingestion` | PASS | Import-time syntax compilation succeeded for backend and ingestion files. |
| Frontend production build | `npm run build` in `frontend` | PASS | TypeScript build and Vite bundle succeeded: 864 modules, 6.89 s. Bundle warning: JS asset is 1,170.55 kB (318.22 kB gzip). |
| Project pytest suite | `venv\Scripts\python.exe -m pytest -q` | NOT RUNNABLE | `pytest` is not installed and the repository has no pytest configuration. This is an execution gap, not a passing test result. |
| Installed SGP4 package regression suite | `venv\Scripts\python.exe -m unittest sgp4.tests -q` | PASS | 45 dependency tests passed in 1.481 s. This validates the installed dependency, not application integration. |
| Wrapper agreement | Inline Python: `backend.propagation.propagate_position()` vs a direct `Satrec.sgp4()` call for a fixed ISS-format TLE at `2024-01-01T00:00:00Z` | PASS | SGP4 error code 0; maximum position delta 0.0 km; maximum velocity delta 0.0 km/s. This is a wrapper-equivalence check, not an independent truth benchmark. |
| Vectorized path | Inline Python: `propagate_positions_vectorized()` for the same fixed record/time | PASS | Returned one record, with a 412.430 km computed altitude and expected state-vector fields. |
| Isolated one-record Plan encounter test | `evaluate_launch_conjunctions()` with a state vector deliberately co-located with its one catalog record | INCONCLUSIVE | The command produced no result before the 30-second execution limit, despite the vectorized primitive returning immediately on the same input. No root cause was inferred; the Plan encounter end-to-end path requires dedicated profiling/regression coverage. |
| Docker / PostgreSQL health | `docker compose ps` | NOT TESTABLE | Docker Desktop Linux engine pipe was unavailable. No services were started or modified. |
| Runtime process inspection | PowerShell `Get-Process python,uvicorn,node,docker` | NO RELEVANT PROCESS FOUND | No existing application process was observed at inspection time. |

## Exact wrapper result

```text
{'sgp4_error': 0,
 'position_max_abs_delta_km': 0.0,
 'velocity_max_abs_delta_km_s': 0.0,
 'mean_motion_rev_per_day': 15.5,
 'epoch_jd': 2460310.5}
```

## Checks not claimed

The following could not be completed responsibly and therefore have no pass/fail claim:

* SQL counts, TLE freshness/duplicate distributions, actual database health, and ingestion history;
* API/DB/background-worker concurrency with a real pool;
* complete route/API contract exercise;
* CelesTrak current-feed availability and last-success behavior;
* Vallado independent numerical comparisons from a separately sourced test-vector dataset;
* anomaly precision, recall, false positives, and false negatives against labelled events;
* OEM parsing and validation—there is no parser/upload implementation to exercise;
* browser rendering and live frontend/API field compatibility.

## Reproducible future validation sequence

1. Start Docker Desktop, then run `docker compose up -d` from the repository root.
2. Use the existing read-only checker: `venv\Scripts\python.exe backend\db_health_check.py --out arectretrue\db_health_runtime.md`.
3. Start the API with `ENABLE_BACKGROUND_JOBS=false` to prevent ingestion/alert mutations during API checks.
4. Run explicitly versioned project tests from a dedicated test directory/runner; do not execute arbitrary `tmp/test_*.py` scripts as a formal suite.
5. Add separate official Vallado vector fixtures and a known-frame transform reference before claiming propagation accuracy.
