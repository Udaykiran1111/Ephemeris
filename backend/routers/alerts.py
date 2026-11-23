import json

from fastapi import APIRouter, Depends, Query, HTTPException
from backend.db import get_pool
from backend.schemas import AlertOut
from backend.auth import require_role
from backend.audit import log_action

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
async def list_alerts(
    status: str | None = Query(None, pattern="^(open|acknowledged|dismissed)$"),
    rule: str | None = Query(None),
    hours: int = Query(24 * 14, description="Look back window, default 14 days"),
    actor: str = Query("anonymous"),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, entity_id, related_entity_id, rule, trigger_value,
                   threshold_value, detail, created_at, status
            FROM alerts
            WHERE created_at > now() - (interval '1 hour' * $1)
              AND ($2::text IS NULL OR status = $2)
              AND ($3::text IS NULL OR rule = $3)
            ORDER BY created_at DESC
            """,
            hours, status, rule,
        )
    await log_action(actor, "view", "alert", None, {"status": status, "rule": rule, "hours": hours})
    
    import json
    res = []
    for r in rows:
        d = dict(r)
        if isinstance(d["detail"], str):
            try:
                d["detail"] = json.loads(d["detail"])
            except Exception:
                d["detail"] = {}
        res.append(d)
    return res


@router.patch("/{alert_id}/status", response_model=AlertOut)
async def update_alert_status(
    alert_id: int,
    new_status: str = Query(..., pattern="^(open|acknowledged|dismissed)$"),
    user: dict = Depends(require_role("analyst")),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE alerts SET status = $1 WHERE id = $2 RETURNING *",
            new_status, alert_id,
        )
    if not row:
        raise HTTPException(404, "Alert not found")
    await log_action(user["username"], "update_alert", "alert", alert_id, {"new_status": new_status})
    
    d = dict(row)
    if isinstance(d["detail"], str):
        try:
            d["detail"] = json.loads(d["detail"])
        except Exception:
            d["detail"] = {}
    return d
