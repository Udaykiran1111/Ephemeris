"""
Cross-reference: given an alert, find other alerts on the same entity or
its related_entity (for conjunction/co-orbital alerts) within a time
window -- the orbital-domain equivalent of "what else was happening
around this event."
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from backend.db import get_pool
from backend.auth import get_current_user
from backend.audit import log_action

router = APIRouter(prefix="/correlate", tags=["correlate"])


@router.get("/alert/{alert_id}")
async def correlate_around_alert(
    alert_id: int,
    window_hours: int = Query(72, description="Time window around the alert to search"),
    user: dict = Depends(get_current_user),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        alert = await conn.fetchrow(
            "SELECT id, entity_id, related_entity_id, created_at FROM alerts WHERE id = $1",
            alert_id,
        )
        if not alert:
            raise HTTPException(404, "Alert not found")

        relevant_entity_ids = [alert["entity_id"]]
        if alert["related_entity_id"]:
            relevant_entity_ids.append(alert["related_entity_id"])

        related_alerts = await conn.fetch(
            """
            SELECT a.id, a.entity_id, a.rule, a.trigger_value, a.threshold_value,
                   a.created_at, e.name AS entity_name, e.norad_id
            FROM alerts a
            JOIN entities e ON e.id = a.entity_id
            WHERE a.id != $1
              AND a.entity_id = ANY($2::bigint[])
              AND a.created_at BETWEEN $3::timestamptz - ($4 || ' hours')::interval
                                    AND $3::timestamptz + ($4 || ' hours')::interval
            ORDER BY a.created_at DESC
            """,
            alert_id, relevant_entity_ids, alert["created_at"], window_hours,
        )

        entity_info = await conn.fetch(
            "SELECT id, name, norad_id, object_type FROM entities WHERE id = ANY($1::bigint[])",
            relevant_entity_ids,
        )

    await log_action(user["username"], "query", "correlation", alert_id, {"window_hours": window_hours})

    return {
        "alert_id": alert_id,
        "entities_involved": [dict(r) for r in entity_info],
        "related_alerts": [dict(r) for r in related_alerts],
    }
