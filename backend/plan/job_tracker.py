"""
Ephemeris Plan Pillar - Batch Job Progress Tracker

execute_adaptive_batch (and run_best_hour_scan) can take real wall-clock time
for larger candidate counts, and the person watching the UI deserves real
progress, not a fake percentage. This module tracks an in-memory job record
that a background task updates candidate-by-candidate, and that the frontend
polls via GET /plan/machines/{id}/run-status/{job_id}.

Session-scoped in-memory store, same deliberate tradeoff as history_store.py -
swap for Redis/DB-backed tracking later if jobs need to survive a restart.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from backend.plan.models import MasterBatchPlanResponse, BestHourResult


@dataclass
class BatchJob:
    job_id: str
    machine_id: str
    status: str  # "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED"
    total: int
    completed: int = 0
    phase: str = "Queued"
    batch_result: MasterBatchPlanResponse | None = None
    best_hour_result: BestHourResult | None = None
    error: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class JobNotFoundError(KeyError):
    pass


class _JobTracker:
    def __init__(self) -> None:
        self._jobs: dict[str, BatchJob] = {}

    def create_job(self, machine_id: str, total: int) -> BatchJob:
        job_id = f"JOB-{uuid.uuid4().hex[:8].upper()}"
        job = BatchJob(job_id=job_id, machine_id=machine_id, status="QUEUED", total=total)
        self._jobs[job_id] = job
        return job

    def get_job(self, job_id: str) -> BatchJob:
        try:
            return self._jobs[job_id]
        except KeyError as exc:
            raise JobNotFoundError(job_id) from exc

    def update(self, job_id: str, **fields: Any) -> None:
        job = self.get_job(job_id)
        for k, v in fields.items():
            setattr(job, k, v)
        job.updated_at = datetime.now(timezone.utc).isoformat()

    def mark_progress(self, job_id: str, completed: int, phase: str, total: int | None = None) -> None:
        fields: dict[str, Any] = {"status": "RUNNING", "completed": completed, "phase": phase}
        if total is not None:
            fields["total"] = total
        self.update(job_id, **fields)

    def mark_completed(self, job_id: str, batch_result: MasterBatchPlanResponse, best_hour_result: BestHourResult | None) -> None:
        self.update(
            job_id,
            status="COMPLETED",
            completed=self.get_job(job_id).total,
            phase="Complete",
            batch_result=batch_result,
            best_hour_result=best_hour_result,
        )

    def mark_failed(self, job_id: str, error: str) -> None:
        self.update(job_id, status="FAILED", phase="Failed", error=error)


# Module-level singleton, mirrors history_store.py's `store` pattern.
tracker = _JobTracker()
