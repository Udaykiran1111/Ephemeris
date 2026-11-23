# EPHEMERIS Phase 1 — protected reproducible baseline

**Completed:** 18 October 2026 (Asia/Kolkata)

**Mode:** read-only inspection plus baseline documentation/tooling. No application logic was changed. No database, Docker volume, migration, ingestion, external feed, or `tmp` script was run. No file was deleted.

## Decision

**NO-GO for scientific code changes.**

The runtime database cannot be reached, the original Git metadata is absent, no formal project test suite exists, and the FastAPI startup routine has a local-file deletion side effect even with demo data disabled. The next scientific phase should not begin until the minimum blockers in [Next safe step](#next-safe-step) are resolved and a runtime health report is captured.

## 1. Preserved evidence

The five initial audit reports remain in `arectretrue/`. Their Phase 1 entry hashes are:

```text
README.md=57BBB6623637B78228F2E5B701839FFCE5BBE278B5E6BE67356A2FB017A23562
AUDIT_REPORT.md=2C1DBC83FED85B00DB3B0FC99C6380EA112DEC0F22885EBC4E88CAF68753678A
SYSTEM_ARCHITECTURE.md=ABAC5257FD4EFF1175CA60279A52D4314FADFD09788B355438E0425DB6CA4D17
TEST_EVIDENCE.md=96BFD29CBE2574B9945283CD56BBDB2AA888435FA17A273CBC7F84F3F0B8A0CD
REPOSITORY_HYGIENE_REPORT.md=2F21DD393D8A4CF331401CA7F4AE5E3D5891CC06B7B5F3493AC0452FE61C9C4F
```

New Phase 1 artifacts are this report and `Run-Phase1Baseline.ps1` only. This runner never executes `tmp/`, never launches FastAPI, and only runs the DB health checker when its caller explicitly supplies `-WithDatabase`.

## 2. Source-control recovery

### Actual result

Commands executed:

```powershell
Get-ChildItem -Force -Recurse -Directory -Filter .git
git -C . rev-parse --show-toplevel
git -C . status --short --branch
rg -n --hidden --glob '!venv/**' --glob '!frontend/node_modules/**' --glob '!arectretrue/**' '(github\.com|gitlab\.com|git@|remote\s*=|\.gitmodules|GIT_DIR)' .
```

No `.git` directory or `.git` file exists in the workspace. Both Git commands return that the directory is not a Git repository. The remote-string search found package dependency/sponsor URLs only; it found no repository remote, `.gitmodules`, or `GIT_DIR` pointer. There is no in-workspace metadata source from which the original repository can be restored.

### Safe proposal; not performed

Do **not** run `git init` until the user approves a new repository baseline. The safe procedure is:

1. Make an external, read-only copy/backup of the entire workspace and retain the Phase 1 hash manifest.
2. Create a narrow `.gitignore` that excludes `.env`, `venv/`, `frontend/node_modules/`, generated `frontend/dist/`, Python caches, and runtime logs—but does **not** hide source, migrations, scientific fixtures, reports, or `arectretrue/`.
3. Run `git init` locally, inspect `git status`, and stage paths deliberately; never use `git add -A` on the first baseline.
4. Verify `git diff --cached -- . ':!.env'` contains no secret and no unwanted runtime database/cache data.
5. Make an initial local commit only after the staged inventory is approved. Add a remote only after the user supplies the authoritative repository URL and confirms the intended visibility.

This procedure creates version control without exposing `.env` contents or discarding the existing workspace. It is intentionally proposed rather than performed.

## 3. Docker, PostgreSQL and PostGIS

### Actual result

Docker CLI is installed at:

```text
C:\Program Files\Docker\Docker\resources\bin\docker.exe
```

Docker Desktop is installed, but its Linux engine is unavailable. `docker version`, `docker compose ps`, `docker ps -a`, and `docker volume ls` all fail with:

```text
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine;
check if the path is correct and if the daemon is running:
open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.
```

`docker context ls` confirms the selected `desktop-linux` context points at that missing pipe. TCP port 5435 is closed. The attempted Windows network probe was not permitted to use its CIM resource, but its result was `POSTGRES_PORT_5435_TCP_SUCCEEDED=False`.

**Database status: NOT ACCESSIBLE.** The read-only `backend/db_health_check.py` was not executed, so there are no actual entity counts, classifications, TLE freshness measurements, history coverage figures, or duplicate-query results to report. They remain unverified.

### Minimum safe restoration steps

1. Start Docker Desktop manually and wait until it reports the Linux engine is running. Do not reset Docker Desktop, prune resources, or recreate any volume.
2. Confirm `docker version` shows both Client and Server, then run only `docker compose ps` from this repository. Inspect existing container/volume state first.
3. If `ephemeris1-db` already exists but is stopped, request/confirm whether starting that existing container is acceptable. Do **not** run `docker compose down -v`, `docker volume rm`, `docker system prune`, or any reset action.
4. When port 5435 is listening and the database responds, run:

   ```powershell
   .\arectretrue\Run-Phase1Baseline.ps1 -WithDatabase
   ```

   The only database action in that explicit path is the existing read-only health checker. Save its result as `arectretrue/db_health_runtime.md`.

## 4. Lifespan, background jobs and seed/demo data

### Actual configuration status

The root `.env` contains keys for `DATABASE_URL`, Space-Track values, poll interval, public URL and Brevo. Its values were not printed. It does **not** define `ENABLE_BACKGROUND_JOBS` or `SEED_DEMO_DATA`; neither value was present in the parent process environment.

`backend/main.py` interprets a missing `ENABLE_BACKGROUND_JOBS` as `true`, then schedules ingestion, anomaly, conjunction, and SATCAT loops. `backend/seed_ops.py` interprets a missing `SEED_DEMO_DATA` as `false`, so it avoids demo database pruning/seeding—but it attempts to remove `delete_result.txt` if that local file exists. At inspection it did **not** exist.

The following process-local check was run; it does not write `.env` or start FastAPI:

```powershell
$env:ENABLE_BACKGROUND_JOBS='false'
$env:SEED_DEMO_DATA='false'
# imports backend.config and reports only booleans, never DATABASE_URL
```

Output:

```text
DATABASE_URL_CONFIGURED=True
EFFECTIVE_ENABLE_BACKGROUND_JOBS=False
EFFECTIVE_SEED_DEMO_DATA=False
```

No API server was launched because the database is unavailable. It would also be inappropriate to call the current startup path read-only without guarding the `delete_result.txt` removal. This is a confirmed startup-side-effect concern, not an implemented fix.

For a later controlled API run, start a new PowerShell process with:

```powershell
$env:ENABLE_BACKGROUND_JOBS='false'
$env:SEED_DEMO_DATA='false'
uvicorn backend.main:app
```

Use it only after the database is reachable, after confirming `delete_result.txt` is absent or explicitly protected, and after recording the effective settings. Do not start the ingestion module.

## 5. Repeatable test baseline

There is no `tests/` directory, no `pytest.ini`, `pyproject.toml`, `tox.ini`, `setup.cfg`, or project test runner. `pytest` is not installed. The frontend scripts are `dev`, `build`, and `preview` only.

`Run-Phase1Baseline.ps1` establishes the repeatable safe baseline:

| Check | Default behavior |
|---|---|
| Effective safety flags | Sets process-local `ENABLE_BACKGROUND_JOBS=false` and `SEED_DEMO_DATA=false`, reports booleans only. |
| Python static check | Compiles `backend` and `ingestion`. |
| Dependency regression | Runs the installed `sgp4.tests` unittest suite. |
| Project tests | Runs `unittest discover -s tests` only if a formal `tests/` directory is added. |
| Frontend | Runs the existing production build unless `-SkipFrontend` is supplied. |
| Database | Skips by default; `-WithDatabase` runs the existing read-only health checker. |
| `tmp/` | Never runs it. |

The earlier baseline outcomes remain: backend/ingestion compilation PASS; installed `sgp4` suite PASS (45 tests); frontend build PASS; project pytest NOT RUNNABLE because the package/configuration is absent.

The new runner was executed once as `./arectretrue/Run-Phase1Baseline.ps1 -SkipFrontend`. Its actual result was:

```text
DATABASE_URL_CONFIGURED=True
EFFECTIVE_ENABLE_BACKGROUND_JOBS=False
EFFECTIVE_SEED_DEMO_DATA=False
Ran 45 tests in 0.255s
OK
FORMAL_PROJECT_TESTS=SKIPPED (tests/ directory is absent)
DATABASE_HEALTH=SKIPPED (run with -WithDatabase only after Docker/PostGIS health is verified)
```

## 6. `tmp` script classification

There are 59 Python files matching test naming conventions under `tmp/`.

| Class | Count | Treatment |
|---|---:|---|
| Static signals for DB/network/process/delete interaction | 38 | Preserve; do not run without an individual safety review and, where necessary, isolated DB/network approval. |
| No such static signal | 21 | Preserve; these are **not** automatically trusted or run. They require import/API-staleness review and a formal test migration. |

Examples of DB or mutating candidates include `test_fuse_escalation.py` (inserts an alert), `test_conjunction_before_after.py`, `test_watch_radius.py`, database connection checks, API probes and feed-fetch checks. The first static inspection of `test_master.py` exposes imports and APIs that no longer match the current implementation; it is historical evidence, not a valid test result. `test_gemini_response.py` imports a non-current `backend.database` module. These scripts must not be counted as passing coverage.

Potentially useful isolated science/reference material includes `test_sgp4_vectorized.py`, `test_physics_validation.py`, `test_physics_analysis.py`, `test_guidance_clean.py`, `test_guidance_fix.py`, `test_pslv_sso_run.py` and `test_single_opt.py`. Their expected values, import compatibility and lack of external side effects must be reviewed before they are promoted into a formal test suite.

## 7. Exact Phase 1 failures and blockers

| Item | Outcome | Reason |
|---|---|---|
| Restore original Git metadata | Blocked | No `.git`, remote metadata or Git pointer in the workspace. |
| Docker API/Compose state | Blocked | `desktop-linux` named pipe is absent. |
| PostgreSQL/PostGIS availability | Blocked | Docker engine unavailable; port 5435 closed. |
| Database health report | Not run | Requires a reachable database; no assumptions made. |
| API startup test | Not run | Requires reachable DB and current lifecycle has a local-file removal side effect. |
| Formal project tests | Not runnable | No formal test directory/runner; pytest absent. |

## Next safe step

The required next step is to restore Docker Desktop’s Linux engine without resetting its data, inspect the existing Compose state, and then run the explicit read-only health checker. After its output is captured, obtain approval to initialize Git using the staged, secret-safe procedure above. Only then should the coordinate-frame and independent orbital-mechanics validation phase begin.
