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
