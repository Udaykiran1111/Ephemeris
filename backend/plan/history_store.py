"""
Ephemeris Plan Pillar - Machine & Run History Store

In-memory store for "Machines" (a saved mission/vehicle configuration) and
their run history (batch runs + best-hour scans), backing the Launch // Plan
UI's history rail.

Deliberately session-scoped (process-local dict, cleared on restart) per
project decision: persistence to Postgres is deferred until closer to
deployment. Swapping this module for a DB-backed implementation later should
not require changing routes.py - keep the function signatures stable.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from backend.plan.models import (
    MissionRequest,
    MasterBatchPlanResponse,
    BestHourResult,
    MachineSummary,
    MachineDetail,
    BatchRunSummary,
    BestHourRunSummary,
)


@dataclass
class BatchRunRecord:
    run_id: str
    created_at: str
    result: MasterBatchPlanResponse
    best_hour_result: BestHourResult | None = None


@dataclass
class BestHourRunRecord:
    run_id: str
    created_at: str
    result: BestHourResult


@dataclass
class MachineRecord:
    machine_id: str
    config: MissionRequest
    created_at: str
    batch_runs: list[BatchRunRecord] = field(default_factory=list)
    best_hour_runs: list[BestHourRunRecord] = field(default_factory=list)


class MachineNotFoundError(KeyError):
    pass


class RunNotFoundError(KeyError):
    pass


class _HistoryStore:
    def __init__(self) -> None:
        self._machines: dict[str, MachineRecord] = {}

    def create_machine(self, config: MissionRequest) -> MachineRecord:
        machine_id = f"MACHINE-{uuid.uuid4().hex[:8].upper()}"
        record = MachineRecord(
            machine_id=machine_id,
            config=config,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._machines[machine_id] = record
        return record

    def get_machine(self, machine_id: str) -> MachineRecord:
        try:
            return self._machines[machine_id]
        except KeyError as exc:
            raise MachineNotFoundError(machine_id) from exc

    def list_machines(self) -> list[MachineSummary]:
        summaries = []
        for m in self._machines.values():
            all_run_times = [r.created_at for r in m.batch_runs] + [r.created_at for r in m.best_hour_runs]
            summaries.append(
                MachineSummary(
                    machine_id=m.machine_id,
                    mission_name=m.config.mission_name,
                    vehicle_class=m.config.vehicle_class,
                    created_at=m.created_at,
                    last_run_at=max(all_run_times) if all_run_times else None,
                    batch_run_count=len(m.batch_runs),
                    best_hour_run_count=len(m.best_hour_runs),
                )
            )
        summaries.sort(key=lambda s: s.created_at, reverse=True)
        return summaries

    def get_machine_detail(self, machine_id: str) -> MachineDetail:
        m = self.get_machine(machine_id)
        return MachineDetail(
            machine_id=m.machine_id,
            config=m.config,
            created_at=m.created_at,
            batch_runs=[
                BatchRunSummary(
                    run_id=r.run_id,
                    created_at=r.created_at,
                    total_simulated=r.result.total_simulated,
                    top_plan_count=len(r.result.top_plans),
                    rejected_count=len(r.result.rejection_ledger),
                    best_score=(r.result.top_plans[0].score_breakdown.total_score if r.result.top_plans else None),
                    included_best_hour_scan=r.best_hour_result is not None,
                )
                for r in m.batch_runs
            ],
            best_hour_runs=[
                BestHourRunSummary(
                    run_id=r.run_id,
                    created_at=r.created_at,
                    best_hour_offset=(r.result.best_entry.hour_offset if r.result.best_entry else None),
                    best_launch_time=(r.result.best_entry.candidate_launch_time if r.result.best_entry else None),
                )
                for r in m.best_hour_runs
            ],
        )

    def add_batch_run(
        self,
        machine_id: str,
        result: MasterBatchPlanResponse,
        best_hour_result: BestHourResult | None = None,
    ) -> BatchRunRecord:
        m = self.get_machine(machine_id)
        record = BatchRunRecord(
            run_id=result.batch_id,
            created_at=result.generated_at,
            result=result,
            best_hour_result=best_hour_result,
        )
        m.batch_runs.append(record)
        return record

    def add_best_hour_run(self, machine_id: str, result: BestHourResult) -> BestHourRunRecord:
        m = self.get_machine(machine_id)
        record = BestHourRunRecord(run_id=result.run_id, created_at=result.generated_at, result=result)
        m.best_hour_runs.append(record)
        return record

    def get_batch_run(self, machine_id: str, run_id: str | None = None) -> BatchRunRecord:
        m = self.get_machine(machine_id)
        if not m.batch_runs:
            raise RunNotFoundError(run_id or "<no batch runs>")
        if run_id is None:
            return m.batch_runs[-1]
        for r in m.batch_runs:
            if r.run_id == run_id:
                return r
        raise RunNotFoundError(run_id)

    def get_best_hour_run(self, machine_id: str, run_id: str | None = None) -> BestHourRunRecord:
        m = self.get_machine(machine_id)
        if not m.best_hour_runs:
            raise RunNotFoundError(run_id or "<no best-hour runs>")
        if run_id is None:
            return m.best_hour_runs[-1]
        for r in m.best_hour_runs:
            if r.run_id == run_id:
                return r
        raise RunNotFoundError(run_id)


# Module-level singleton - mirrors the original _batch_store global pattern,
# scoped to the Plan pillar's process.
store = _HistoryStore()
