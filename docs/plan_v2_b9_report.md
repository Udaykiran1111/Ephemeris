# Plan V2 B9: end-to-end check on live (read-only)

Run 2026-11-27 08:22:10 – 08:23:26 UTC on branch `remediation/audit-2026-11`. Owner instruction: B9 only, read-only, `SEED_DEMO_DATA=false`, nothing that writes demo rows.

Tool: `tools/plan_v2/e2e_live_readonly.py`. Raw output: `logs/planv2_b9_e2e_readonly.json` (gitignored).
Result: **36/36 checks passed. No row was written to the live database.**

---

## 1. How read-only was enforced

| Guard | Detail |
|---|---|
| Server-side read-only | Every connection the tool opens has `default_transaction_read_only = on`: the router's asyncpg pool (installed as `backend.db._pool`) and the parity snapshot (`REPEATABLE READ, READ ONLY`). PostgreSQL itself refuses any write. Checked first: `SHOW transaction_read_only` = `on`, and a no-row `UPDATE plan_sweep_runs … WHERE false` raised `ReadOnlySQLTransactionError`. |
| No demo seeding | Only `backend.routers.plan` is mounted on a bare FastAPI app. `SEED_DEMO_DATA=false` and `ENABLE_BACKGROUND_JOBS=false` are set before any backend import. Checked at the end: `backend.main` and `backend.seed_ops` were never imported. |
| Save-on-finish (B6) | The job's normal save ran, and the server **refused** it: `saved: false, reason: "Could not save the sweep (ReadOnlySQLTransactionError)."` (sweep and single screen). This is the expected outcome of a read-only check, not a defect. |
| Row counts | `plan_sweep_runs`, `plan_trajectories`, `plan_screen_results`, `alerts`, `cases`, `ingestion_runs`, `tle_history`: count and max id identical before and after (sweeps 1, screens 3, trajectories 3, alerts 41,048, cases 1, ingestion_runs 83, tle_history 754,788). Re-read once more after the offline test suite ran: unchanged. |
| No network | The flow reads the database only. No CelesTrak, Space-Track, IERS or other request. |

**Not exercised because it writes:** inserting a saved sweep, the retention trigger, and the UPDATE-refusal trigger. Both triggers are present on live (`plan_sweep_runs_retain`, `plan_sweep_runs_no_update`, read from `pg_trigger`) and were behaviour-tested on the scratch copy in B6. The **read side** of persistence was exercised on the row already on live (§ 3).

## 2. Inputs

| Item | Value |
|---|---|
| Trajectory | Synthetic 550 km ascent (`tests/fixtures/synthetic_ascent.py`): 900 s, 61 states 15 s apart, `source.synthetic = true`, declared window 2026-11-27 00:00–06:00 UTC |
| Swept window | 2026-11-27 00:00:00 – 02:00:00 UTC, 1-s steps, 7,201 liftoff times |
| Catalogue | Shared scope (0 Space-Track rows; mode `views`). Newest `active` success 2026-11-27 06:30:38 UTC (ledger row 109); ingestion state at load DEGRADED |
| Database | Live, migrations up to 011 (011 applied 2026-11-26 19:16 UTC) |

## 3. Checks

| # | Check | Result |
|---|---|---|
| 1 | Pool read-only; a write is refused | OK |
| 2 | 401 without a token | OK |
| 3 | Saved-sweeps list 200, note `None` (011 applied) | OK |
| 4 | Existing saved sweep #1 readable by its owner (summary SHA-256 verified on read); export is an attachment with the warning; another user gets 404 on both | OK |
| 5 | `POST /plan/v2/sweeps` → 202, shared scope | OK |
| 6 | Job COMPLETED in **24.3 s** (phases Preparing → Screening → Summarising → Done, 136/136 blocks); save refused by the read-only server | OK |
| 7 | Result carries the 18 SDS warning, the planning pre-check label, the SYNTHETIC banner, `radius-v3`, `eop: none`; 7,201 per-second entries; wording lint (no "safe", "cleared", "no-go", "window open", "probability") | OK |
| 8 | Another user: 404 on the job and on its per-liftoff detail | OK |
| 9 | Per-liftoff detail at the closest second (01:16:16 UTC, engine 1.0 km) and at the window start: 200, warning present, wording lint clean | OK |
| 10 | **Oracle:** `POST /plan/v2/screen` at 01:16:16 (13.2 s) gives the same outcome (CLOSE_APPROACH) and the same 6 encounters as the sweep's detail | OK |
| 11 | Parity: the engine run directly on a read-only snapshot equals the API job on `window_outcome`, `liftoff_seconds`, `blocked_intervals`, `low_confidence_intervals`, `unresolved_total`, `objects_screened` | OK |
| 12 | Writable tables unchanged | OK |
| 13 | `backend.main` / `seed_ops` never imported | OK |

## 4. What the sweep says

| Item | Value |
|---|---|
| Window outcome | **CANNOT_SCREEN** |
| Liftoff seconds | CLOSE_APPROACH 6,652 (92.4 %), CANNOT_SCREEN 549, CLEAR 0 |
| Blocked intervals | 46; low-confidence intervals 29 |
| Tiers (closest resolved approach per second) | under 10 km: 180 · 10–25 km: 1,133 · 25 km to radius: 5,339 · none inside: 549 |
| Closest | STARLING 4 (NORAD 57386), 1.0 km at T+497 s for liftoff 01:16:16 UTC, 12.2 km/s, element set 0.1 d old, radius 75 km |
| Objects screened (in band) | 14,789 |
| Unresolved | 12,043: 11,839 manoeuvring or drag-affected (radius-v3), 168 radius over 300 km, 26 older than 14 d, 10 other |
| Not screened | 15,816 catalogued objects with no element set |
| Frame conversion | no EOP, bound 475 m (largest radius 6,923 km) |
| Sampling | 61 supplied → 901 points at 1 s, Hermite self-check 8.1 m (limit 100 m) |
| Engine | 8,101 τ steps, SGP4 58.5 s CPU, screen 31.7 s CPU, 57,069 candidate rows |

## 5. Findings for the owner

1. **A B9 row was already on live before this run.** `plan_sweep_runs` id 1 (owner `b9-e2e-synthetic`, shared, synthetic, same trajectory and window) was created at **2026-11-27 08:17:07 UTC**. That matches the untracked draft `tools/plan_v2/e2e_live.py`, which does a normal save (one INSERT). It was not made by this read-only run (which started at 08:22:10). It is left untouched: it is synthetic-labelled, visible only to that user id, and the retention trigger limits it. The draft script is **not committed**; running it again would write another row. The owner decides whether to keep, archive or delete the draft.
2. **This run agrees with row 1** on every compared field (outcome, per-verdict seconds, interval totals, unresolved, objects screened). Both used the same newest `active` fetch (ledger row 109).
3. **Stale docstring:** `start_sweep_v2` in `backend/routers/plan.py` still says "Read-only; nothing is stored (B6)". Since B6 the job saves on finish. Not changed here (B9 only).
4. **Ingestion is running.** The ledger shows scheduled fetches today (active 06:30, SATCAT 07:00 UTC), and the state at load was DEGRADED. No ledger row was added during the run.
5. **Every LEO window reads CANNOT_SCREEN today**, as the design predicted. Under radius-v3 the count is dominated by station-keeping constellations (11,839), not by stale element sets.

## 6. Offline verification

Offline suite 511/511 OK (`tools/run_tests.py`, with `ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false`); frontend build OK. The seed and background-job lines in the test log come from `tests/test_step1_safety.py`, which patches the environment and uses a fake pool. The live counts were re-read after the suite and are unchanged.
