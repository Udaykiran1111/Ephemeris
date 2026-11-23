"""Alerts API.

Default list: CRITICAL and HIGH only, unsuppressed (same-assembly conjunctions
and legacy per-object catalog gaps are suppressed), catalog_gap excluded.
Lifecycle: open -> acknowledged -> closed, or open -> closed. Closing requires
a reason. 'dismissed' is legacy-only and is never written.
"""
import json

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.alerting.severity import DEFAULT_VISIBLE, LEVELS, RANK, classify
from backend.audit import log_action
from backend.auth import require_role
from backend.db import get_pool
from backend.schemas import AlertOut

router = APIRouter(prefix="/alerts", tags=["alerts"])

ALERT_COLUMNS = """
    a.id, a.entity_id, a.related_entity_id, a.rule, a.trigger_value, a.threshold_value,
    a.detail, a.created_at, a.status, a.severity, a.severity_reason, a.severity_model,
    a.suppressed_reason, a.acknowledged_by, a.acknowledged_at, a.closed_by, a.closed_at,
    a.close_reason
"""


def _shape(row) -> dict:
    """Row -> API dict, with label/experimental derived from the same severity module."""
    d = dict(row)
    if isinstance(d.get("detail"), str):
        try:
            d["detail"] = json.loads(d["detail"])
        except Exception:
            d["detail"] = {}
    d["detail"] = d.get("detail") or {}
    sev = classify(d["rule"], d.get("trigger_value"), d["detail"],
                   max_element_age_days=d["detail"].get("max_element_age_days"))
    if not d.get("severity"):           # not yet backfilled: compute, flag as provisional
        d["severity"], d["severity_reason"] = sev.level, sev.reason
        d["severity_provisional"] = True
    d["label"] = sev.label
    d["experimental"] = sev.experimental
    return d


def severities_at_or_above(minimum: str) -> list[str]:
    return [lvl for lvl in LEVELS if RANK[lvl] <= RANK[minimum]]


@router.get("", response_model=list[AlertOut])
async def list_alerts(
    status: str | None = Query(None, pattern="^(open|acknowledged|closed|dismissed)$"),
    rule: str | None = Query(None),
    min_severity: str = Query(DEFAULT_VISIBLE[-1], pattern="^(critical|high|medium|low|info)$",
                              description="Default 'high' -> Critical and High only"),
    include_suppressed: bool = Query(False, description="Include same-assembly / superseded alerts"),
    hours: int = Query(24 * 14, ge=1, le=24 * 365, description="Look-back window, default 14 days"),
    limit: int = Query(500, ge=1, le=5000),
    actor: str = Query("anonymous"),
):
    levels = severities_at_or_above(min_severity)
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {ALERT_COLUMNS}
            FROM alerts a
            WHERE a.created_at > now() - (interval '1 hour' * $1)
              AND ($2::text IS NULL OR a.status = $2)
              AND ($3::text IS NULL OR a.rule = $3)
              AND ($3::text IS NOT NULL OR a.rule <> 'catalog_gap')
              AND ($4::boolean OR a.suppressed_reason IS NULL)
              AND (a.severity = ANY($5::text[]) OR a.severity IS NULL)
            ORDER BY a.created_at DESC
            LIMIT $6
            """,
            hours, status, rule, include_suppressed, levels, limit,
        )
    out = [s for s in (_shape(r) for r in rows) if s["severity"] in levels]
    await log_action(actor, "view", "alert", None,
                     {"status": status, "rule": rule, "hours": hours, "min_severity": min_severity})
    return out


class CloseRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=2000)


async def _transition(alert_id: int, sql: str, args: tuple, allowed_from: tuple[str, ...],
                      user: dict, action: str, audit: dict) -> dict:
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            current = await conn.fetchval("SELECT status FROM alerts WHERE id = $1 FOR UPDATE", alert_id)
            if current is None:
                raise HTTPException(404, "Alert not found")
            if current not in allowed_from:
                raise HTTPException(409, f"Cannot {action} an alert that is '{current}'")
            row = await conn.fetchrow(sql, alert_id, *args)
    await log_action(user["username"], action, "alert", alert_id, {"from": current, **audit})
    return _shape(row)


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge_alert(alert_id: int, user: dict = Depends(require_role("analyst"))):
    return await _transition(
        alert_id,
        f"""UPDATE alerts a SET status = 'acknowledged', acknowledged_by = $2, acknowledged_at = now()
            WHERE id = $1 RETURNING {ALERT_COLUMNS}""",
        (user["username"],), ("open",), user, "acknowledge_alert", {},
    )


@router.post("/{alert_id}/close", response_model=AlertOut)
async def close_alert(alert_id: int, body: CloseRequest = Body(...),
                      user: dict = Depends(require_role("analyst"))):
    reason = body.reason.strip()
    if len(reason) < 3:
        raise HTTPException(422, "A close reason is required")
    return await _transition(
        alert_id,
        f"""UPDATE alerts a SET status = 'closed', closed_by = $2, closed_at = now(), close_reason = $3
            WHERE id = $1 RETURNING {ALERT_COLUMNS}""",
        (user["username"], reason), ("open", "acknowledged"), user, "close_alert", {"reason": reason},
    )


@router.patch("/{alert_id}/status", response_model=AlertOut, deprecated=True)
async def update_alert_status(
    alert_id: int,
    new_status: str = Query(..., pattern="^(acknowledged|closed|dismissed|open)$"),
    user: dict = Depends(require_role("analyst")),
):
    """Legacy endpoint. Only 'acknowledged' is accepted; use /acknowledge or /close."""
    if new_status == "acknowledged":
        return await acknowledge_alert(alert_id, user)
    raise HTTPException(400, "Use POST /alerts/{id}/close with a reason; 'dismissed' and reopening "
                             "are no longer supported")
