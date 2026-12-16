# Plan V2, step B5: sweep engine, jobs, workers, and the live synthetic sweep (2026-11-26)

**Decisions applied first** (separate commit `b690da3`): `POST /plan/v2/screen` was disabled with a 503 until this step. It now runs through the engine.

Also applied:
- the 100 m self-check is kept;
- the B4 § 7 limits are applied, with the **public-deployment default window set to 4 h** (`EPHEMERIS_DEPLOYMENT=public`) until it is measured on the real host.

## 1. What was built

| Part | File | What |
|---|---|---|
| Engine | `backend/plan/sweep.py` | Design § 3.1, the Earth-fixed formulation. Per τ second: SGP4 for all in-band objects (the objects are built **once per worker**), TEME → PEF, a bounding-sphere filter, then a KD-tree over the fixed trajectory curve queried with **each object's own radius**. NumPy aggregation to the closest approach per (liftoff second, object). The trajectory is handled in fractional-second groups, so supplied non-integer times are still exact. |
| Same rules as V1 | `conjunction.py`, `provided_screen.py` (refactored, **behaviour unchanged**: all 422 earlier tests pass) | The radius rule, epoch classification and report finalisation now live in shared functions (`effective_screening_radius`, `classify_catalog_epochs`, `finalize_report`). `screen_provided_trajectory` is split into `prepare_screen` and `finish_screen`. The engine uses the same functions. |
| Per-liftoff status | engine | Exact per liftoff second: stale > 14 d and "epoch after the final sample" are computed per liftoff; unpropagated means an SGP4 error at any of that liftoff's samples; decayed means the SATCAT date is before the liftoff date. Verdict order unchanged: CLOSE_APPROACH → CANNOT_SCREEN → CLEAR. |
| Per-liftoff detail | `SweepEngine.detail(k)` | The V1-shaped result for one liftoff, assembled by `prepare_screen`/`finish_screen` from an engine-built report. For each matched object it **re-does V1's own selection**: the same propagation inputs, the same rounding, and the same "first strictly smaller rounded miss" rule. **It is identical to the single V1-path screen** (§ 3). |
| Window result | `SweepEngine.summary()` | Per-second counts, blocked intervals (≤ 500 listed, ≤ 25 objects each, nearest first), separate low-confidence intervals, top close-approach objects, the window-wide unresolved list and banner (unchanged functions), and the "Not screened: N" sentence (unchanged). It also carries the 18 SDS warning, the planning pre-check label, the synthetic banner, the computed no-EOP bound and the radius model. |
| Workers | `backend/plan/workers.py` | Spawned processes with `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` and `MKL_NUM_THREADS=1`. The workers rule is `EPHEMERIS_PLAN_V2_WORKERS`, or else max(1, logical − 2) capped at 6. The hard stop is `EPHEMERIS_PLAN_V2_MAX_SWEEP_S`, default 300 s. |
| Jobs | `backend/plan/sweep_jobs.py` | In memory. One sweep running plus one queued; a third request gets 409. Progress is reported in blocks. Cancel and the hard stop terminate the worker processes and keep no partial result. A job is visible only to the user who started it (404 for anyone else), and an owner-scope job is never served to a shared-scope request. The engine runs in a thread that only waits on the processes. Nothing is persisted (B6). |
| Endpoints | `backend/routers/plan.py` | `POST /plan/v2/sweeps` (202 + job id) and `GET /plan/v2/sweeps/{id}` (status, progress, result). `POST …/{id}/cancel`. `GET …/{id}/at?liftoff_utc=` returns the V1-shaped detail for one second of a completed sweep, computed in a thread. `POST /plan/v2/screen` is **re-enabled as a zero-length engine job** (202 + job id). Window and liftoff refusals (UTC, declared window, limit, leap seconds) all come before any database read. |
| V1 screens off the event loop | `backend/plan/workers.run_v1_screen_in_worker` | `/plan/provided-trajectory/screen` and `/plan/screens` now run the **unchanged** V1 function in a worker process: the same function on the same inputs, which the equivalence tests confirm. At most 2 run at once, with the 5-min hard stop (503). Overhead is about 1–2 s of process start per screen. |

## 2. Tests (`tests/test_plan_v2_sweep.py`, 30 tests)

| Test | Result |
|---|---|
| **Oracle:** the sweep's per-liftoff detail at **20 random liftoffs** equals the single V1-path screen (B3) | Identical (every field except `screened_at`) on two catalogues: one where CLEAR is possible, and one with a 20-day-old object and an unbuildable OMM. Also identical at 5 liftoffs around the encounter, and the per-second verdicts match too. |
| Zero-length window | Equal to the single screen |
| Stale ingestion | Every liftoff CANNOT_SCREEN; window outcome CANNOT_SCREEN |
| Worker processes vs in-process | Identical rows and summary (2 spawned workers) |
| **Injected object at 74.9 / 75.1 km** (a propagator stub rides the curve radially offset, fresh element set) | 74.9 km: CLOSE_APPROACH at that liftoff, minimum 74.9 km. 75.1 km: no row and CLEAR at that liftoff. |
| Vectorised radius vs the V1 rule | Equal at 4,001 ages from 0 to 40 d |
| Intervals | Blocked seconds = sum of blocked intervals; low-confidence intervals contain only unresolved objects and never block |
| Unresolved / not-screened | Banner and sentence unchanged |
| **Scope isolation** | Another user's job → 404; an owner-scope job requested in shared scope → 404; cancel and detail follow the same rule |
| **Cancellation** | In-process and with 2 worker processes (stopped within seconds, status CANCELLED, no result kept). The hard stop gives STOPPED, naming EPHEMERIS_PLAN_V2_MAX_SWEEP_S. |
| Queue | One running + one queued; a third is refused; cancelling the queued job frees the slot |
| **Wording lint** | No "safe", "cleared", "go/no-go", "window open" or "probability" anywhere in a window result or detail |
| V1 screen in a worker | Equal to the direct call, on 3 catalogues |
| Settings | Workers rule; public deployment 4 h; worker environment restored after use |
| Endpoints | 401 without a token; window refusals give 422 before any DB read; deployment window limit; job visibility; detail 409 before completion |

**Suite: 454/454 offline tests**, and the frontend build is OK.

## 3. Live run: synthetic 550 km sweep (read-only, shared scope, nothing stored)

`tools/plan_v2/run_sweep_live.py`:
- **Read-only, twice:** two `REPEATABLE READ, READ ONLY` transactions, both rolled back, both showing `transaction_read_only = on`. One read the catalogue and ingestion status, the other the feed context and the not-screened count.
- **Shared scope** through the 010 views.
- **Nothing written;** the result went only to `logs/planv2_b5_live_sweep.json`, which is git-ignored.

| Item | Value |
|---|---|
| Trajectory | SYNTHETIC kinematic ascent, 550 km, 900 s, supplied every 15 s, 1-s grid after Hermite |
| Window | 2026-11-27 00:00:00 → 02:00:00 UTC: **7,201 liftoff seconds** |
| Catalogue | 19,966 rows; **14,793 in the altitude band**; ingestion OK (last success 2026-11-26 14:30 UTC) |
| Workers / time | 6 workers (the approved rule on this machine): **16.9 s** sweep, 1.1 s preparation, 0.2 s summary. One per-liftoff detail took 0.9 s. |
| Main process | Peak working set 129 MB |

**Result at 75 km (the current radius model):**

| Liftoff seconds | Count | Share |
|---|---:|---:|
| **CLOSE_APPROACH** (an object with an element set ≤ 14 d old inside its radius) | **7,188** | **99.8 %** |
| CANNOT_SCREEN (no approach by resolved objects, but unresolved objects in band) | 13 | 0.2 % |
| CLEAR | **0** | 0 % |

- **Blocked intervals: 4**, covering almost all of the window:
  - 00:00:00–00:14:06 (847 s, 223 objects);
  - 00:14:09–00:21:08 (420 s, 110 objects);
  - 00:21:10–00:22:06 (57 s, 16 objects);
  - 00:22:17–02:00:00 (5,864 s, 2,081 objects).

  The gaps between them are 2, 1 and 10 s long, and those are the 13 CANNOT_SCREEN seconds.
- **Unresolved: 26 objects**, all with element sets older than 14 days. Banner: "Cannot be CLEAR: 26 object(s) have element sets older than 14 days; for 11 of them the CelesTrak feeds Ephemeris fetches publish nothing newer."
- **Low-confidence intervals: 6.** These are approaches by those stale objects only: FENGYUN 1C DEB (twice), COSMOS 2251 DEB, 2024-110C, FLOCK 4H-11 and FLOCK 4G-13. None of them block.
- **Not screened:** "Not screened: 15,816 catalogued object(s) … have no element set in Ephemeris…"
- **At a single liftoff (00:00:00):** 3 objects inside the radius: STARLINK-36699 at 48.1 km (T+423 s), STARLINK-37977 at 71.1 km, STARLINK-5485 at 74.5 km. Each liftoff second is typically blocked by only a few objects, but over the window the set keeps changing.

**Top objects by number of blocked liftoff seconds** (all element sets 0.8–1.1 d old):

| NORAD | Name | Type | Liftoff seconds | Closest (km) |
|---:|---|---|---:|---:|
| 69502 | STARS-X | payload | 73 | 17.2 |
| 41599 | CARTOSAT-2C | payload | 69 | 4.8 |
| 64898 | SKYKRAFT-4D | payload | 69 | 26.2 |
| 67255 | 2025-313H | payload | 68 | 13.4 |
| 64874 | PEXT (BARD) | payload | 61 | 35.0 |
| 43831 | SAUDISAT 5A | payload | 53 | 6.9 |
| 57169–57171 | 2023-091D/E/F | payload | 53 each | 48.6–49.9 |
| 68361 | RASSVET-3 2 | payload | 47 | 38.1 |

**Closest sampled approaches:**
- STARLINK-31451, 1.13 km (liftoff 00:28:49, T+396 s);
- STARLINK-11098 [DTC], 1.41 km;
- STARLING 4, 1.43 km;
- STARLINK-34681, 1.47 km;
- STARLINK-34276, 1.64 km.

**How to read this.**
- It is a planning pre-check, "inside the screening radius". It is not a statement about collision risk.
- With a fixed 75 km radius and a trajectory that coasts in the most crowded shell (about 550 km), nearly every liftoff second has some catalogued object within 75 km at some sample. The result says little about which seconds are better.
- It is exactly the finding B4 anticipated. It bears on the radius decision (B8): an age-scaled radius built on measured errors would be smaller for fresh element sets, but the approved D5 keeps 75 km as the floor.
- The synthetic trajectory's 360-s coast at the target altitude dominates. A real ascent that hands over to the operator at insertion would be screened over a shorter time.

## 4. Remaining items and decisions

1. **Other Plan routes still compute on the event loop:** machine batch runs, best-hour scans and the PDF exports. I did not change them; the same worker mechanism would apply. Should I do it next?
2. **Declared window vs deployment limit.** The B1 validator rejects a V2 file whose *declared* `valid_liftoff_window_utc` is longer than the deployment's window limit. On the public deployment (4 h), a supplier file declaring 6 h would be refused, although a 4-h sweep inside it would be fine. Should the limit apply only to the requested sweep window?
3. **Screen time:** a V1 screen now takes about 1–2 s longer (worker start-up). The single-liftoff V2 screen is a zero-length sweep (16 blocks for a 900-s trajectory), plus worker start-up. That is **estimated** at a few seconds, not measured on live; before, it blocked the API for 4–5 min.
4. **Not persisted:** sweeps are lost on restart (migration 011 is B6).
5. **Fixture finding (pre-existing V1 behaviour):** a malformed TLE (garbage lines) builds silently with mean motion 0, and the altitude prefilter drops it instead of keeping it as unresolved. Ingestion validation rejects such records, so none exist on live. Logged here only.
