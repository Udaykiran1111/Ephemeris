"""Alerts API.

Default list: CRITICAL and HIGH only, unsuppressed (same-assembly conjunctions
and legacy per-object catalog gaps are suppressed), catalog_gap excluded.
Lifecycle: open -> acknowledged -> closed, or open -> closed. Closing requires
a reason. 'dismissed' is legacy-only and is never written.
"""
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.alerting.severity import DEFAULT_VISIBLE, LEVELS, RANK, classify
from backend.audit import log_action
from backend.auth import decode_token, require_role
from backend.db import get_pool
from backend.schemas import AlertOut

router = APIRouter(prefix="/alerts", tags=["alerts"])

ALL_TIME_HOURS = 24 * 365 * 30          # "all": every alert the database holds
MONITOR_QUIET_AFTER = timedelta(hours=48)
MONITOR_TASKS = ("anomaly_task", "conjunction_task")      # never started by the API since 2026-12-06
# The monitor process (python -m backend.monitors --once) records each run in monitor_runs (migration 013).
ACTIVE_FOOTER = ("Automated alerts: TLE-based screening, not operational; no collision probability; "
                 "last run {when} UTC.")
LAST_MONITOR_RUN_SQL = """
SELECT finished_at, alerts_written FROM monitor_runs
WHERE status = 'success' ORDER BY finished_at DESC LIMIT 1
"""
# Rules the risk monitors write. catalog_gap is retired (now one ingestion status) and is NOT monitor
# output for this purpose; rows suppressed as synthetic test data were never produced by a monitor.
MONITORED_RULES = ("orbit_decay_anomaly", "maneuver_detected", "conjunction_risk", "co_orbital_proximity")
NEWEST_MONITOR_ALERT_SQL = """
    SELECT max(created_at) FROM alerts
    WHERE rule = ANY($1::text[])
      AND suppressed_reason IS DISTINCT FROM 'synthetic_test_data'
"""


def monitor_status(newest_alert_at: datetime | None, monitors_running: bool, now: datetime,
                   last_run: dict | None = None) -> dict:
    """Is the absence of alerts meaningful?

    Active: the monitor process (backend.monitors) finished a successful run in the last 24 h (last_run from
    monitor_runs): the footer shows ACTIVE_FOOTER with that run's time. Otherwise the previous rule, unchanged:
    inactive = no monitor alert for > 48 h (or never), with the "monitors inactive" banner."""
    finished = (last_run or {}).get("finished_at")
    if finished is not None and now - finished <= timedelta(hours=24):
        when = finished.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
        return {
            "inactive": False,
            "active": True,
            "monitors_running": True,
            "last_run_at": finished.isoformat(),
            "last_run_alerts_written": (last_run or {}).get("alerts_written"),
            "active_message": ACTIVE_FOOTER.format(when=when),
            "newest_alert_at": newest_alert_at.isoformat() if newest_alert_at else None,
            "quiet_threshold_hours": int(MONITOR_QUIET_AFTER.total_seconds() // 3600),
            "message": None,
            "checked_at": now.isoformat(),
        }
    quiet = newest_alert_at is None or now - newest_alert_at > MONITOR_QUIET_AFTER
    since = newest_alert_at.astimezone(timezone.utc).strftime("%Y-%m-%d") if newest_alert_at else None
    if not quiet:
        message = None
    elif since is None:
        message = "Alert monitors have never produced an alert; an absence of alerts does not mean there is no risk."
    elif monitors_running:
        message = (f"Alert monitors running but no alert produced since {since}; "
                   "an absence of alerts does not mean there is no risk.")
    else:
        message = (f"Alert monitors inactive since {since} (no monitor run in the last 24 h); "
                   "an absence of alerts does not mean there is no risk.")
    return {
        "inactive": quiet,
        "active": False,
        "last_run_at": finished.isoformat() if finished else None,
        "last_run_alerts_written": (last_run or {}).get("alerts_written"),
        "active_message": None,
        "monitors_running": monitors_running,
        "newest_alert_at": newest_alert_at.isoformat() if newest_alert_at else None,
        "quiet_threshold_hours": int(MONITOR_QUIET_AFTER.total_seconds() // 3600),
        "message": message,
        "checked_at": now.isoformat(),
    }


@router.get("/monitor-status")
async def get_monitor_status(request: Request):
    """Public, read-only: newest alert written by a risk monitor (decay, maneuver, conjunction, co-orbital;
    not retired catalog_gap rows or synthetic test rows) + whether the anomaly/conjunction loops run here.
    Used for the Alerts-tab banner and the footer note. Contains no alert content."""
    pool = get_pool()
    async with pool.acquire() as conn:
        newest = await conn.fetchval(NEWEST_MONITOR_ALERT_SQL, list(MONITORED_RULES))
        last_run = None
        if await conn.fetchval("SELECT to_regclass('public.monitor_runs') IS NOT NULL"):     # migration 013
            row = await conn.fetchrow(LAST_MONITOR_RUN_SQL)
            last_run = dict(row) if row else None
    return monitor_status(newest, last_run is not None and last_run.get("finished_at") is not None
                          and datetime.now(timezone.utc) - last_run["finished_at"] <= timedelta(hours=24),
                          datetime.now(timezone.utc), last_run)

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
    hours: int = Query(24 * 14, ge=1, le=ALL_TIME_HOURS,
                       description=f"Look-back window, default 14 days; {24 * 365 * 30} = all"),
    limit: int = Query(500, ge=1, le=5000),
    actor: str = Query("anonymous"),
    request: Request = None,
):
    levels = severities_at_or_above(min_severity)
    # Read from the request (not a declared header): the list stays a public route; a valid token only adds names.
    signed_in = _valid_token(request.headers.get("authorization") if request is not None else None)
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
    if not signed_in:                       # the public list never names analysts
        for s in out:
            s["acknowledged_by"] = s["closed_by"] = None
    return out


def _valid_token(authorization: str | None) -> bool:
    if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
        return False
    try:
        decode_token(authorization[7:])
        return True
    except Exception:
        return False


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
