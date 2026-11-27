"""Single ingestion-health status (replaces per-object catalog_gap alerts)."""
from fastapi import APIRouter

from backend.db import get_pool
from pipeline.status import get_ingestion_status

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.get("/status")
async def ingestion_status():
    """OK | DEGRADED | STALE from the ingestion_runs ledger only. Read-only."""
    pool = get_pool()
    async with pool.acquire() as conn:
        st = await get_ingestion_status(conn)
    return {
        "state": st["state"],
        "reasons": st["reasons"],
        "last_success_at": st.get("last_success_at"),
        "newest_epoch": st.get("newest_epoch"),
        "required_groups": st.get("required_groups", []),
        "supplementary_groups": st.get("supplementary_groups", {}),
        "failing_groups": st.get("failing_groups", []),
        "checked_at": st.get("checked_at"),
        "label": "Ingestion stale" if st["state"] == "STALE" else
                 "Ingestion degraded" if st["state"] == "DEGRADED" else "Ingestion current",
    }


@router.get("/scheduler")
async def scheduler_state():
    """Controlled scheduler state for the footer: both kill switches, halt, last tick, next due per job.
    Read-only; this endpoint never runs a job."""
    from datetime import datetime, timezone

    from pipeline import scheduler

    pool = get_pool()
    async with pool.acquire() as conn:
        row = await scheduler.read_state(conn)
        attempts = await scheduler.last_attempts(conn)
    d = scheduler.plan_tick(datetime.now(timezone.utc), attempts, env_on=scheduler.env_enabled(), db_row=row,
                            launches_on=scheduler.launches_enabled())
    effective = d["action"] in ("run", "idle")
    return {
        "effective": "on" if effective else d["action"],      # on | disabled | halted
        "reason": d["reason"],
        "env_enabled": d["env_enabled"], "db_enabled": d["db_enabled"],
        "halted_at": d["halted_at"], "halted_reason": d["halted_reason"],
        "last_tick_at": row.get("last_tick_at") if row else None,
        "last_tick_result": row.get("last_tick_result") if row else None,
        "next_due": d["next_due"],
        "launches_enabled": d["launches_enabled"], "launch_backoff_until": d["launch_backoff_until"],
        "launch_next_due": d["launch_next_due"],
        "jobs": [{"name": j.name, "every_hours": j.every.total_seconds() / 3600} for j in scheduler.JOBS],
    }
