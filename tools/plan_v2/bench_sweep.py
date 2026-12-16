"""
Plan V2, step B4: measure SGP4 cost and memory for the window sweep on the live catalogue.

    venv\\Scripts\\python.exe -m tools.plan_v2.bench_sweep --out logs/planv2_b4_bench.json

* Database: ONE connection, ONE `REPEATABLE READ, READ ONLY` transaction, always rolled back.
  It reads the screening catalogue in the **shared** scope (the same query the Plan screen uses)
  and the ingestion status, then disconnects. Nothing is written. The URL is never printed.
* No network.
* Trajectory: the labelled SYNTHETIC ascent (tests/fixtures/synthetic_ascent.py, not a real
  vehicle), 550 km, 900 s, resampled to 1 s by the B3 code.
* The sweep kernel here is a BENCHMARK PROTOTYPE of the algorithm in docs/internal/plan_v2_design.md
  section 3.1 (objects converted to the Earth-fixed frame once per second, one KD-tree over the
  fixed trajectory curve). It counts candidate pairs; it is not the B5 engine and produces no
  verdicts.
* Worker counts are run with the process CPU affinity restricted (Windows API, inherited by the
  worker processes): all logical CPUs, two performance cores, two efficiency cores. Peak memory is
  each process's own peak working set (Windows API).
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import math
import multiprocessing as mp
import os
import platform
import sys
import time
from ctypes import wintypes
from datetime import datetime, timedelta, timezone

import numpy as np

BLOCK_S = 60
R_MAX_KM = 126.0          # largest radius at the 14-day limit today: 25 km x 3.35 x 1.5 (provided)
WINDOW_START = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)


# ─── Windows process memory / affinity ────────────────────────────────────────

class _PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


def _win():
    """kernel32/psapi with explicit argument types (a 64-bit HANDLE must not be passed as a C int)."""
    k, p = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("psapi", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.GetCurrentProcess.argtypes = []
    k.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    k.GetProcessAffinityMask.restype = wintypes.BOOL
    k.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    k.SetProcessAffinityMask.restype = wintypes.BOOL
    p.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    p.GetProcessMemoryInfo.restype = wintypes.BOOL
    return k, p


def memory_mb() -> dict:
    if os.name != "nt":
        import resource
        return {"peak_working_set_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0}
    k, p = _win()
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(_PMC)
    if not p.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        raise OSError(f"GetProcessMemoryInfo failed ({ctypes.get_last_error()})")
    return {"peak_working_set_mb": pmc.PeakWorkingSetSize / 2 ** 20, "peak_private_mb": pmc.PeakPagefileUsage / 2 ** 20}


def current_affinity() -> int | None:
    if os.name != "nt":
        return None
    k, _ = _win()
    proc, system = ctypes.c_size_t(), ctypes.c_size_t()
    k.GetProcessAffinityMask(k.GetCurrentProcess(), ctypes.byref(proc), ctypes.byref(system))
    return proc.value


def set_affinity(mask: int | None) -> int | None:
    """Restrict this process (and the workers it starts) to `mask`; returns the previous mask."""
    if os.name != "nt" or mask is None:
        return None
    k, _ = _win()
    h = k.GetCurrentProcess()
    proc, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not k.GetProcessAffinityMask(h, ctypes.byref(proc), ctypes.byref(system)):
        raise OSError(f"GetProcessAffinityMask failed ({ctypes.get_last_error()})")
    if not k.SetProcessAffinityMask(h, mask):
        raise OSError(f"SetProcessAffinityMask failed ({ctypes.get_last_error()})")
    return proc.value


# ─── Catalogue (read-only) ────────────────────────────────────────────────────

async def load_catalogue() -> dict:
    import asyncpg

    from backend import data_scope
    from backend.config import load_settings
    from backend.plan.provided_screen import fetch_screening_catalog
    from pipeline.status import get_ingestion_status

    t0 = time.perf_counter()
    conn = await asyncpg.connect(load_settings().database_url, timeout=20)
    try:
        tx = conn.transaction(isolation="repeatable_read", readonly=True)
        await tx.start()
        try:
            await conn.execute("SET LOCAL statement_timeout = '300s'")
            ro = await conn.fetchval("SHOW transaction_read_only")
            iso = await conn.fetchval("SHOW transaction_isolation")
            mode = await data_scope.initialise(conn)
            catalog = await fetch_screening_catalog(conn, data_scope.SHARED)
            ingestion = await get_ingestion_status(conn)
        finally:
            await tx.rollback()
    finally:
        await conn.close()
    for rec in catalog:
        if isinstance(rec.get("omm"), str):
            rec["omm"] = json.loads(rec["omm"])
    return {"catalog": catalog, "ingestion": ingestion, "read_only": ro, "isolation": iso,
            "scope_mode": mode["mode"], "fetch_s": time.perf_counter() - t0}


# ─── Worker (one per process) ─────────────────────────────────────────────────

_W: dict = {}


def _init_worker(records, traj_itrf, traj_t, window_start_ts, window_len_s):
    from scipy.spatial import cKDTree
    from sgp4.api import SatrecArray

    from backend.elements import satrec_from_record
    t0 = time.perf_counter()
    sats = []
    for rec in records:
        try:
            sats.append(satrec_from_record(rec))
        except Exception:
            pass
    _W.update(arr=SatrecArray(sats), n=len(sats), tree=cKDTree(traj_itrf), traj_t=np.asarray(traj_t),
              centre=traj_itrf.mean(axis=0),
              bs_radius=float(np.linalg.norm(traj_itrf - traj_itrf.mean(axis=0), axis=1).max()),
              w0=window_start_ts, wlen=window_len_s, build_s=time.perf_counter() - t0)


def _block(tau0_s: float) -> dict:
    from sgp4.api import jday

    from backend.plan import frames
    w = _W
    taus = tau0_s + np.arange(BLOCK_S, dtype=float)           # absolute UNIX seconds
    base = datetime.fromtimestamp(tau0_s, tz=timezone.utc)
    jd, fr0 = jday(base.year, base.month, base.day, base.hour, base.minute, base.second)
    fr = fr0 + np.arange(BLOCK_S) / 86400.0
    t0 = time.perf_counter()
    err, r, _v = w["arr"].sgp4(np.full(BLOCK_S, jd), fr)       # (N, T, 3)
    t1 = time.perf_counter()
    theta = frames.gmst82(np.full(BLOCK_S, jd), fr)
    cand_pairs = hits = 0
    rot_s = kd_s = 0.0
    for k in range(BLOCK_S):
        a = time.perf_counter()
        ok = err[:, k] == 0
        x, y, z = r[ok, k, 0], r[ok, k, 1], r[ok, k, 2]
        c, s = math.cos(theta[k]), math.sin(theta[k])
        p = np.column_stack((c * x + s * y, -s * x + c * y, z))     # TEME -> PEF (no EOP)
        near = p[np.linalg.norm(p - w["centre"], axis=1) <= w["bs_radius"] + R_MAX_KM]
        b = time.perf_counter()
        if len(near):
            lists = w["tree"].query_ball_point(near, R_MAX_KM)
            for lst in lists:
                if lst:
                    liftoff = taus[k] - w["traj_t"][lst]
                    inside = (liftoff >= w["w0"]) & (liftoff <= w["w0"] + w["wlen"])
                    cand_pairs += len(lst)
                    hits += int(inside.sum())
        kd_s += time.perf_counter() - b
        rot_s += b - a
    return {"pid": os.getpid(), "sgp4_s": t1 - t0, "rotate_filter_s": rot_s, "kdtree_s": kd_s,
            "pairs": cand_pairs, "in_window": hits, "n": w["n"], "build_s": w["build_s"],
            "affinity": current_affinity(), **memory_mb()}


def run_sweep(records, traj_itrf, traj_t, window_h: float, duration_s: float, workers: int, mask: int | None) -> dict:
    prev = set_affinity(mask)
    try:
        w0 = WINDOW_START.timestamp()
        span = window_h * 3600.0 + duration_s
        blocks = [w0 + i * BLOCK_S for i in range(int(math.ceil(span / BLOCK_S)))]
        t0 = time.perf_counter()
        with mp.get_context("spawn").Pool(workers, initializer=_init_worker,
                                          initargs=(records, traj_itrf, traj_t, w0, window_h * 3600.0)) as pool:
            out = pool.map(_block, blocks, chunksize=1)
        wall = time.perf_counter() - t0
    finally:
        if prev is not None:
            set_affinity(prev)
    by_pid: dict = {}
    for o in out:
        p = by_pid.setdefault(o["pid"], {"peak_working_set_mb": 0.0, "peak_private_mb": 0.0, "build_s": o["build_s"]})
        p["peak_working_set_mb"] = max(p["peak_working_set_mb"], o.get("peak_working_set_mb", 0.0))
        p["peak_private_mb"] = max(p["peak_private_mb"], o.get("peak_private_mb", 0.0))
    return {
        "workers": workers, "affinity_mask": None if mask is None else hex(mask),
        "window_h": window_h, "tau_steps": len(blocks) * BLOCK_S, "objects": out[0]["n"],
        "wall_s": round(wall, 1),
        "cpu_s": {"sgp4": round(sum(o["sgp4_s"] for o in out), 1),
                  "rotate_filter": round(sum(o["rotate_filter_s"] for o in out), 1),
                  "kdtree": round(sum(o["kdtree_s"] for o in out), 1)},
        "candidate_pairs": sum(o["pairs"] for o in out), "pairs_in_window": sum(o["in_window"] for o in out),
        "worker_build_s_max": round(max(p["build_s"] for p in by_pid.values()), 2),
        "worker_peak_working_set_mb_max": round(max(p["peak_working_set_mb"] for p in by_pid.values()), 1),
        "worker_peak_private_mb_max": round(max(p["peak_private_mb"] for p in by_pid.values()), 1),
        "workers_peak_working_set_mb_sum": round(sum(p["peak_working_set_mb"] for p in by_pid.values()), 1),
        "processes_seen": len(by_pid),
        "worker_affinity_masks": sorted({hex(o["affinity"]) for o in out if o.get("affinity") is not None}),
    }


# ─── Single-thread measurements ────────────────────────────────────────────────

def sgp4_microbench(records) -> dict:
    from sgp4.api import SatrecArray, jday

    from backend.elements import satrec_from_record
    t0 = time.perf_counter()
    sats = [satrec_from_record(r) for r in records]
    build = time.perf_counter() - t0
    arr = SatrecArray(sats)
    jd, fr = jday(2026, 11, 27, 0, 0, 0)
    frs = fr + np.arange(BLOCK_S) / 86400.0
    best = float("inf")
    for _ in range(3):
        a = time.perf_counter()
        arr.sgp4(np.full(BLOCK_S, jd), frs)
        best = min(best, time.perf_counter() - a)
    return {"objects": len(sats), "build_satrecs_s": round(build, 3),
            "us_per_object_time": round(best / (len(sats) * BLOCK_S) * 1e6, 3)}


def v1_path_per_sample(records, samples: int = 10) -> dict:
    """The V1 screen's propagation call (rebuilds the SGP4 objects every sample), timed per sample."""
    from backend.propagation import propagate_positions_vectorized
    times = []
    for k in range(samples):
        a = time.perf_counter()
        propagate_positions_vectorized(records, at_time=WINDOW_START + timedelta(seconds=k))
        times.append(time.perf_counter() - a)
    per = float(np.median(times))
    return {"objects": len(records), "median_s_per_sample": round(per, 3),
            "extrapolated_901_samples_s": round(per * 901, 0), "samples_timed": samples}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--skip-6h", action="store_true")
    args = ap.parse_args(argv)

    from backend.plan.conjunction import prefilter_catalog_by_altitude
    from backend.plan.provided_screen import exclude_decayed
    from backend.plan.screen_v2 import resample
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document
    from tests.fixtures.synthetic_ascent import synthetic_ascent

    result: dict = {"machine": {"platform": platform.platform(), "logical_cpus": os.cpu_count(),
                                "python": sys.version.split()[0]}}
    loaded = asyncio.run(load_catalogue())
    catalog = loaded["catalog"]
    ing = loaded["ingestion"]
    result["database"] = {"read_only": loaded["read_only"], "isolation": loaded["isolation"],
                          "scope": "shared", "scope_mode": loaded["scope_mode"], "fetch_s": round(loaded["fetch_s"], 1),
                          "catalogue_rows": len(catalog), "ingestion_state": ing.get("state"),
                          "last_success_at": str(ing.get("last_success_at"))}
    in_orbit, decayed = exclude_decayed(catalog, WINDOW_START)
    band550 = prefilter_catalog_by_altitude(in_orbit, max_trajectory_alt_km=549.7, buffer_km=100.0)
    band2000 = prefilter_catalog_by_altitude(in_orbit, max_trajectory_alt_km=2000.0, buffer_km=100.0)
    result["catalogue"] = {"in_orbit": len(in_orbit), "decayed_excluded": decayed,
                           "band_550_km_trajectory": len(band550), "band_2000_km_trajectory": len(band2000)}

    traj = validate_v2_document(synthetic_ascent(duration_s=900.0, step_s=15.0,
                                                 window_start=WINDOW_START, window_hours=6.0), V2Result()).trajectory
    grid, r_itrf, _v, _info = resample(traj)
    result["trajectory"] = {"kind": "SYNTHETIC kinematic ascent, 550 km", "points": len(grid), "duration_s": float(grid[-1])}

    result["sgp4_single_thread_band550"] = sgp4_microbench(band550)
    result["sgp4_single_thread_all_in_orbit"] = sgp4_microbench(in_orbit)
    result["v1_path_single_screen"] = v1_path_per_sample(band550)
    print(json.dumps(result, indent=2), flush=True)

    runs = []
    configs = [("all logical CPUs, workers = logical - 2", os.cpu_count() - 2, None, 2.0),
               ("2 performance cores (logical 0 and 2), workers = 2", 2, 0b101, 2.0),
               ("2 efficiency cores (logical 4 and 5), workers = 2", 2, 0b110000, 2.0)]
    if not args.skip_6h:
        configs.append(("all logical CPUs, workers = logical - 2", os.cpu_count() - 2, None, 6.0))
    for label, workers, mask, hours in configs:
        res = run_sweep(band550, r_itrf, grid, hours, float(grid[-1]), workers, mask)
        res["label"] = label
        runs.append(res)
        print(json.dumps(res), flush=True)
    result["sweeps_band550"] = runs
    result["main_process_memory"] = {k: round(v, 1) for k, v in memory_mb().items()}
    text = json.dumps(result, indent=2, default=str)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
