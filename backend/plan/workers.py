"""
Worker processes for Plan screens (Plan V2, Step B5).

Screens are CPU-bound. Run on the API's event loop, they block every other request
(docs/internal/plan_v2_b4_report.md section 0). Everything here runs them in separate processes and
only waits for them from a thread, so the event loop stays free.

* Worker processes are started with OPENBLAS_NUM_THREADS=1 and OMP_NUM_THREADS=1: by default
  OpenBLAS commits about 850 MB per process for per-thread buffers (B4 measurement).
* Worker count (sweeps): EPHEMERIS_PLAN_V2_WORKERS if set (1..logical CPUs), otherwise
  max(1, logical CPUs - 2) capped at 6 (B4 report section 7, approved). A 2-core deployment
  sets EPHEMERIS_PLAN_V2_WORKERS=2.
* Hard stop: EPHEMERIS_PLAN_V2_MAX_SWEEP_S (default 300 s) for sweeps and for V1 screens run here.
* `run_v1_screen_in_worker` runs the unchanged V1 provided-trajectory screen in one worker
  process: the same function on the same inputs, so the result is unchanged (tested).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import multiprocessing as mp
import os
import threading
from typing import Any

log = logging.getLogger(__name__)

WORKERS_ENV = "EPHEMERIS_PLAN_V2_WORKERS"
MAX_SWEEP_S_ENV = "EPHEMERIS_PLAN_V2_MAX_SWEEP_S"
DEFAULT_MAX_SWEEP_S = 300.0
WORKER_CAP = 6
THREAD_ENV = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
V1_CONCURRENCY = 2

_env_lock = threading.Lock()
_v1_slots = threading.BoundedSemaphore(V1_CONCURRENCY)


class WorkerTimeout(RuntimeError):
    """A worker exceeded the hard stop and was terminated."""


def default_workers(logical: int | None = None) -> int:
    logical = logical or os.cpu_count() or 1
    raw = os.getenv(WORKERS_ENV, "").strip()
    if raw:
        try:
            value = int(raw)
            if 1 <= value <= logical:
                return value
        except ValueError:
            pass
        log.warning("%s=%r is not an integer from 1 to %d; using the default rule", WORKERS_ENV, raw, logical)
    return min(WORKER_CAP, max(1, logical - 2))


def max_sweep_seconds() -> float:
    raw = os.getenv(MAX_SWEEP_S_ENV, "").strip()
    try:
        value = float(raw) if raw else DEFAULT_MAX_SWEEP_S
    except ValueError:
        value = DEFAULT_MAX_SWEEP_S
    return value if value > 0 else DEFAULT_MAX_SWEEP_S


@contextlib.contextmanager
def worker_env():
    """Environment inherited by processes started inside this block (spawn copies os.environ)."""
    with _env_lock:
        saved = {k: os.environ.get(k) for k in THREAD_ENV}
        os.environ.update(THREAD_ENV)
        try:
            yield
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def new_pool(processes: int, initializer=None, initargs=()):
    """A spawn-context pool whose processes start with the single-thread BLAS settings."""
    with worker_env():
        return mp.get_context("spawn").Pool(processes, initializer=initializer, initargs=initargs)


# ─── Any picklable call in a worker process ─────────────────────────────────────

def _call_blocking(fn, args: tuple, timeout_s: float):
    with _v1_slots:
        pool = new_pool(1)
        try:
            pending = pool.apply_async(fn, args)
            try:
                return pending.get(timeout=timeout_s)
            except mp.TimeoutError as exc:
                raise WorkerTimeout(f"Stopped after {timeout_s:g} s.") from exc
        finally:
            pool.terminate()
            pool.join()


async def run_in_worker(fn, *args):
    """fn(*args) in a separate process (module-level fn, picklable args); the event loop awaits a thread.
    Exceptions raised by fn are re-raised here. At most V1_CONCURRENCY run at once."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _call_blocking, fn, args, max_sweep_seconds())


# ─── V1 provided-trajectory screen in a worker process ─────────────────────────────

def _v1_screen_child(trajectory, catalog, ingestion, kwargs) -> dict:
    from backend.plan.provided_screen import screen_provided_trajectory
    return asyncio.run(screen_provided_trajectory(trajectory, catalog, ingestion, **kwargs))


async def run_v1_screen_in_worker(trajectory, catalog: list[dict], ingestion: dict, **kwargs: Any) -> dict:
    """screen_provided_trajectory(...) in a separate process; the event loop only awaits a thread."""
    return await run_in_worker(_v1_screen_child, trajectory, catalog, ingestion, kwargs)


# ─── PDF exports in a worker process ───────────────────────────────────────────

def machine_pdf_bytes(**kwargs) -> bytes:
    from backend.plan.pdf_report import generate_machine_pdf
    return generate_machine_pdf(**kwargs).getvalue()


def plan_pdf_bytes(**kwargs) -> bytes:
    from backend.plan.pdf_report import generate_plan_pdf
    return generate_plan_pdf(**kwargs).getvalue()


def _kw_call(fn, kwargs):
    return fn(**kwargs)
