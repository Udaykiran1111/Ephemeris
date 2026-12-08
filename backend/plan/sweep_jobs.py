"""
In-memory job tracker for Plan V2 sweeps (Step B5).

* One sweep runs at a time for the whole API, plus a queue of one; a third request is refused
  (design section 3.2).
* Per user (2026-12-06, VM sizing): one job running or queued at a time (409), and at most
  PLAN_SWEEPS_PER_USER_PER_HOUR (default 6) jobs started in any rolling hour (429, SweepRateLimited).
* A job is visible only to the user who started it (404 for anyone else, so its existence is not
  disclosed). An owner-scope job is additionally hidden from any non-owner request.
* Progress = blocks done / blocks total. Cancel and the hard stop (EPHEMERIS_PLAN_V2_MAX_SWEEP_S,
  default 300 s) terminate the worker processes; no partial result is kept.
* The engine runs in a thread that only waits on worker processes, so the event loop stays free.
* Nothing is persisted (migration 011 is step B6); jobs are lost on restart. The newest
  MAX_JOBS_KEPT finished jobs are kept for reading.
"""
from __future__ import annotations

import asyncio
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from backend.data_scope import OWNER

MAX_JOBS_KEPT = 20
FINAL = ("COMPLETED", "FAILED", "CANCELLED", "STOPPED")


class JobNotFound(KeyError):
    pass


class SweepBusy(RuntimeError):
    pass


class SweepRateLimited(SweepBusy):
    """The user started PLAN_SWEEPS_PER_USER_PER_HOUR sweeps in the last hour."""

    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


def sweeps_per_user_per_hour() -> int:
    import os
    try:
        return max(1, int(os.environ.get("PLAN_SWEEPS_PER_USER_PER_HOUR", "6")))
    except ValueError:
        return 6


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class SweepJob:
    job_id: str
    owner_sub: str | None
    scope: str
    kind: str                               # "window" | "single"
    status: str = "QUEUED"                  # QUEUED | RUNNING | COMPLETED | FAILED | CANCELLED | STOPPED
    phase: str = "Queued"
    done: int = 0
    total: int = 0
    created_at: str = field(default_factory=_now)
    started_at: str | None = None
    finished_at: str | None = None
    result: dict | None = None
    error: str | None = None
    engine: Any = None
    cancel_requested: bool = False
    saved: dict | None = None               # B6: {"saved": True, "id": …} or {"saved": False, "reason": …}

    def public(self) -> dict:
        out = {"job_id": self.job_id, "kind": self.kind, "status": self.status, "phase": self.phase,
               "progress": {"done": self.done, "total": self.total,
                            "fraction": round(self.done / self.total, 4) if self.total else (1.0 if self.status == "COMPLETED" else 0.0)},
               "created_at": self.created_at, "started_at": self.started_at, "finished_at": self.finished_at,
               "data_scope": self.scope, "error": self.error, "saved": self.saved}
        if self.status == "COMPLETED":
            out["result"] = self.result
        return out


class SweepTracker:
    def __init__(self) -> None:
        self._jobs: dict[str, SweepJob] = {}
        self._lock = threading.Lock()
        self._running: str | None = None
        self._queued: str | None = None
        self._starts: dict[str, list[float]] = {}           # user -> monotonic start times (rolling hour)

    # visibility -------------------------------------------------------------------
    def get(self, job_id: str, requester_sub: str | None, requester_scope: str) -> SweepJob:
        job = self._jobs.get(job_id)
        if job is None or job.owner_sub != requester_sub or (job.scope == OWNER and requester_scope != OWNER):
            raise JobNotFound(job_id)
        return job

    # lifecycle --------------------------------------------------------------------
    def busy(self, owner_sub: str | None) -> bool:
        """True while this user has a job that is not final (cheap pre-check before loading the catalogue)."""
        with self._lock:
            return any(j.owner_sub == owner_sub and j.status not in FINAL for j in self._jobs.values())

    def create(self, owner_sub: str | None, scope: str, kind: str) -> SweepJob:
        with self._lock:
            user = owner_sub or "anonymous"
            if any(j.owner_sub == owner_sub and j.status not in FINAL for j in self._jobs.values()):
                raise SweepBusy("You already have a sweep running or queued. Wait for it to finish, then try again.")
            now = time.monotonic()
            recent = [t for t in self._starts.get(user, []) if t > now - 3600.0]
            self._starts[user] = recent
            limit = sweeps_per_user_per_hour()
            if len(recent) >= limit:
                wait = int(recent[0] + 3600.0 - now) + 1
                raise SweepRateLimited(f"You have started {limit} sweeps in the last hour (the limit); "
                                       f"try again in {max(1, wait // 60)} min.", wait)
            if self._running and self._queued:
                raise SweepBusy("The sweep engine is busy (one sweep running, one queued). Try again in a minute.")
            recent.append(now)
            job = SweepJob(job_id=uuid.uuid4().hex, owner_sub=owner_sub, scope=scope, kind=kind)
            self._jobs[job.job_id] = job
            if self._running is None:
                self._running = job.job_id
            else:
                self._queued = job.job_id
            self._prune()
            return job

    def cancel(self, job: SweepJob) -> SweepJob:
        job.cancel_requested = True
        if job.status == "QUEUED":
            self._finish(job, "CANCELLED", "Cancelled before it started.")
        return job

    def _prune(self) -> None:
        finished = sorted((j for j in self._jobs.values() if j.status in FINAL), key=lambda j: j.finished_at or "")
        for j in finished[:max(0, len(finished) - MAX_JOBS_KEPT)]:
            self._jobs.pop(j.job_id, None)

    def _finish(self, job: SweepJob, status: str, error: str | None = None) -> None:
        job.status, job.error, job.finished_at = status, error, _now()
        job.phase = {"COMPLETED": "Done", "FAILED": "Failed", "CANCELLED": "Cancelled", "STOPPED": "Stopped"}[status]
        if status != "COMPLETED":
            job.result, job.engine = None, None
        with self._lock:
            if self._running == job.job_id:
                self._running = self._queued
                self._queued = None
            elif self._queued == job.job_id:
                self._queued = None

    async def run(self, job: SweepJob, build_engine: Callable[[], Any], workers: int, max_seconds: float,
                  finalize: Callable[[Any], dict], on_finish: Callable[[SweepJob], Any] | None = None) -> None:
        """Wait for the slot, then run the engine in a thread (workers are separate processes)."""
        while self._running != job.job_id:                # queued behind the running sweep
            if job.status in FINAL:                       # cancelled while queued
                return
            await asyncio.sleep(0.2)
        job.status, job.phase, job.started_at = "RUNNING", "Preparing", _now()
        started = time.monotonic()

        def should_stop() -> str | None:
            if job.cancel_requested:
                return "Cancelled by the user."
            if time.monotonic() - started > max_seconds:
                return f"Stopped after {max_seconds:g} s (hard stop, EPHEMERIS_PLAN_V2_MAX_SWEEP_S)."
            return None

        def progress(done: int, total: int) -> None:
            job.done, job.total, job.phase = done, total, "Screening"

        def work() -> dict:
            engine = build_engine()
            job.engine = engine
            engine.run(workers, progress=progress, should_stop=should_stop)
            reason = should_stop()
            if reason:
                from backend.plan.sweep import SweepStopped
                raise SweepStopped(reason)
            job.phase = "Summarising"
            return finalize(engine)

        from backend.plan.sweep import SweepStopped
        try:
            job.result = await asyncio.get_running_loop().run_in_executor(None, work)
            self._finish(job, "COMPLETED")
        except SweepStopped as exc:
            self._finish(job, "CANCELLED" if job.cancel_requested else "STOPPED", str(exc))
        except Exception as exc:                       # reported, never silently dropped
            self._finish(job, "FAILED", f"{type(exc).__name__}: {exc}")
        if on_finish is not None:                         # B6: persist the finished job (any final status)
            try:
                job.saved = await on_finish(job)
            except Exception as exc:
                job.saved = {"saved": False, "reason": f"Could not save the sweep ({type(exc).__name__})."}


tracker = SweepTracker()
