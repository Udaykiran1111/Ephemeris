# Plan V2, step B4: sweep cost and memory on the live catalogue (2026-11-26)

**Database access:** one connection and one `REPEATABLE READ, READ ONLY` transaction, rolled back. The read was confirmed with `transaction_read_only = on`. It used the **shared** scope, through the migration-010 views (`scope_mode = views`). The fetch took 1.1 s. Nothing was written. No network.

**Tool:** `tools/plan_v2/bench_sweep.py`. Raw results are in `logs/planv2_b4_bench.json`.

**Trajectory:** the labelled SYNTHETIC 550 km ascent (900 s), resampled to 1 s by the B3 code.

**Sweep kernel:** a **benchmark prototype** of design § 3.1. It converts objects to the Earth-fixed frame each second, then runs a KD-tree over the fixed curve. It counts candidate pairs; it is not the B5 engine.

## 0. Finding to fix first: the B3 endpoint blocks the API

- The V1 screen path runs on the API's event loop. `screen_provided_trajectory` does its numerical work synchronously; there is no worker thread or process.
- It rebuilds every SGP4 object at every sample: measured **0.25–0.31 s per sample** for the 14,831 objects in the 550 km band.
- A V2 screen at 1 s over 900 s therefore takes about **230–275 s**, and **the whole API is unresponsive for that time**.
- V1 files at 10–15 s spacing take about 15–25 s, which is the same problem in a smaller form, and it predates V2.
- **Recommendation:** before `/plan/v2/screen` is used on live, B5 should run the single-liftoff screen through the sweep engine (a window of length zero, in a worker process). The sweep engine is 20× faster per object-time, because it builds the SGP4 objects once.
- Until then, the endpoint is correct but slow and blocking. Your call whether to disable it until B5.

## 1. Machine

| Item | Value |
|---|---|
| CPU | Intel Core i5-1335U: **10 physical cores (2 performance + 8 efficiency), 12 logical**. "12-core" in the requests means 12 logical CPUs. |
| RAM | 15.7 GB, of which about 3.2 GB was free at the start |
| Power/thermal | Laptop. Sustained load throttles: the 6-h run used about 1.8× more CPU time per step than the 2-h run. |

## 2. Catalogue (live, shared scope, read-only)

| Measure | Objects |
|---|---:|
| Screening catalogue rows (newest usable set per object) | 19,966 |
| In orbit at 2026-11-27 (decayed excluded: 284) | 19,682 |
| In band for a 550 km trajectory (perigee ≤ 650 km) | **14,831** |
| In band for a 2,000 km trajectory | 18,885 |

## 3. SGP4 and kernel costs

| Measure | Measured | Design estimate (§ 3.4) |
|---|---:|---:|
| SGP4 per object per time step (`SatrecArray`, 60-step blocks, one thread) | **0.20 µs** (0.195–0.216) | 1–2 µs |
| Building the SGP4 objects for 14,831 / 19,682 records | 0.23 s / 0.30 s | 1–3 s |
| V1 path per screened sample (rebuilds the objects each time) | 0.25–0.31 s | not estimated |

SGP4 is **5–10× faster** than I estimated.

**CPU split in the 2-h sweep (10 workers):**
- SGP4: 48.8 CPU-seconds;
- rotation and bounding-sphere filter: 12.7;
- KD-tree query and window test: 8.6.

## 4. Sweep times: estimated against measured

Window W plus the 900-s trajectory, on a 1-s τ grid: 8,100 steps for 2 h and 22,500 for 6 h. N = 14,831.

| Configuration | Window | Design estimate | **Measured wall time** |
|---|---|---:|---:|
| This machine, workers = 10 (logical − 2), all CPUs | 2 h | 20–40 s | **12.8 s** |
| This machine, workers = 10 | 6 h | 1–2 min | **39.4 s** |
| 2 cores, workers = 2, pinned to **2 performance cores** (affinity 0x5, confirmed in both workers) | 2 h | 1.5–3 min | **19.9 s** |
| 2 cores, workers = 2, pinned to **2 efficiency cores** (affinity 0x30) | 2 h | 1.5–3 min | **40.5 s** |
| 2 performance cores | 6 h | 4–8 min | about **55 s** (extrapolated × 2.78, not measured) |
| 2 efficiency cores | 6 h | 4–8 min | about **113 s** (extrapolated, not measured) |

**How the 2-core figures relate to a real host:**
- They simulate a 2-core host by restricting this laptop's CPUs. A real 2-core cloud VM is most likely between the two rows: closer to the efficiency-core figure if its vCPUs are hyperthreads or slower cores.
- The 12 GB RAM limit cannot be simulated; memory is measured below instead.

**Scaling to other cases (linear in N, extrapolated):**
- 2,000 km trajectory (18,885 objects): × 1.27.
- Owner scope after a Space-Track pull (about 30,000 objects): × 2. Laptop only; never on the public deployment.

## 5. Memory

| Process | Peak working set | Peak committed |
|---|---:|---:|
| Main (catalogue, trajectory, pool) | 203 MB | 538 MB |
| Each worker | **163 MB** | **850 MB** with default settings |
| 10 workers in total | 1.63 GB | about 8.5 GB committed |
| 2 workers in total | 326 MB | about 1.7 GB committed |

**The 850 MB commit per worker is OpenBLAS reserving per-thread buffers**, not our data. In a probe of the same steps:

| `OPENBLAS_NUM_THREADS` | Committed after imports, SatrecArray and one SGP4 block | Working set |
|---|---:|---:|
| default (12 threads) | 806 MB | 118 MB |
| **1** | **98 MB** | 116 MB |

**B5 must set `OPENBLAS_NUM_THREADS=1` (and `OMP_NUM_THREADS=1`) in sweep workers.** On this laptop, with about 3 GB free, 10 default workers would commit about 8.5 GB.

My design estimate was ≤ 1 GB for 10 workers. Measured, it is **1.6 GB** of working set; each worker holds about 20 MB per position block plus Python, scipy and the SatrecArray.

## 6. One more input for B5

Within the largest radius (126 km) the 2-h window produced **4.1 million** (object, trajectory-second) candidate pairs, 3.7 million of them with the liftoff inside the window.

**Why so many:** a 550 km ascent ends in the densest shell, the Starlink altitude band. An object close to the curve stays close for many seconds and many liftoff times.

**Consequences for B5:**
- B5 must aggregate in NumPy to the closest approach per (liftoff second, object), rather than looping over pairs in Python.
- Expect many blocked intervals for 550 km at 75 km. That is a result to report honestly, not to tune away.

## 7. Proposed final limits and defaults (for your decision)

| Setting | Proposal | Why |
|---|---|---|
| `EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS` **(laptop / owner machine)** | **6 h** (unchanged) | 39 s measured for 6 h on 10 workers; owner scope (× 2) about 80 s |
| `EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS` **(2-core public deployment)** | **6 h** | Measured 20–41 s for 2 h, extrapolated about 1–2 min for 6 h. The deployment never has owner scope. If the host turns out slower than the efficiency-core figure, lower it to 4 h. |
| `EPHEMERIS_PLAN_V2_WORKERS` | Default **max(1, logical − 2) capped at 6**. A 2-core deployment sets **2** explicitly. | The design's "cores − 2" gives **1** on a 2-core host, which doubles the time. The cap of 6 keeps the working set about 1.2 GB (6 × 163 MB + main); 10 workers needed 1.6 GB for 12.8 s instead of about 18 s (estimated for 6). |
| Worker thread settings | `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` | Section 5 |
| Budget (replaces § 3.4) | 2 h window: ≤ 60 s and ≤ 1.5 GB working set (all processes) on the deployment's worker count | Met everywhere measured: 12.8 / 19.9 / 40.5 s; 1.6 GB on 10 workers falls to about 1.2 GB with the cap of 6 |
| Hard stop | Cancel a sweep after **5 min**, with the reason stated | Guards against a slower host or a much larger catalogue |
| Single-liftoff screen | Through the sweep engine in a worker (section 0) | Not on the event loop |

## 8. Files

- `tools/plan_v2/bench_sweep.py`: the benchmark. It uses the Windows API through ctypes for affinity and memory (psutil is not installed, and no pip was used in this step). Its first run had a ctypes declaration bug (64-bit handles), which reported zero memory and refused the affinity call; it was fixed and the whole benchmark re-run. The figures above are from the second run.
- `logs/planv2_b4_bench.json`, `logs/planv2_b4_bench_run.log`: results (git-ignored).
- No backend change in B4. The tests and build were re-run (section 9).

## 9. Tests and build

424/424 offline tests OK (`logs/planv2_b4_tests.log`); frontend build OK. No new tests: B4 adds only a benchmark tool.
