"""Health for uptime checks and the owner's status line. Read-only; no secrets, no user data.

  GET /health          liveness + database ping (2 s): 200 {"status": "ok", "db": "ok"} or 503 {"status": "error"}.
                       Used by the container healthcheck and an external uptime monitor.
  GET /health/status   one plain-text line, e.g.
                       "ephemeris OK | db ok | ingestion OK, last success 2026-12-06 05:05Z | scheduler on | monitors off"
                       The first word after "ephemeris" is OK / WARN / FAIL, so a keyword check can alert on it.
"""
from __future__ import annotations

import asyncio
import os


async def db_ok(pool, timeout: float = 2.0) -> bool:
    try:
        async with asyncio.timeout(timeout):
            async with pool.acquire() as conn:
                return await conn.fetchval("SELECT 1") == 1
    except Exception:
        return False


def _hm(ts) -> str:
    return ts.strftime("%Y-%m-%d %H:%MZ") if ts is not None and hasattr(ts, "strftime") else "never"


async def _scheduler(conn) -> str:
    env_on = os.environ.get("EPHEMERIS_SCHEDULER_ENABLED", "false").strip().lower() == "true"
    try:
        row = await conn.fetchrow("SELECT enabled, halted_at FROM ingestion_scheduler WHERE id = 1")
    except Exception:
        return "scheduler unknown"
    if row and row["halted_at"] is not None:
        return "scheduler HALTED"
    return "scheduler on" if env_on and row and row["enabled"] else "scheduler off"


async def _monitors(conn) -> str:
    env_on = os.environ.get("EPHEMERIS_MONITORS_ENABLED", "false").strip().lower() == "true"
    try:
        on = await conn.fetchval("SELECT enabled FROM monitor_control WHERE id = 1")
    except Exception:
        return "monitors n/a"                      # before migration 013
    return "monitors on" if env_on and on else "monitors off"


async def status_line(pool) -> tuple[str, str]:
    """(level, line). level: OK | WARN | FAIL."""
    if not await db_ok(pool):
        return "FAIL", "ephemeris FAIL | db unreachable"
    from pipeline.status import get_ingestion_status
    async with pool.acquire() as conn:
        st = await get_ingestion_status(conn)
        sched = await _scheduler(conn)
        mon = await _monitors(conn)
    ing = st["state"]                                # OK | DEGRADED | STALE
    level = "OK" if ing == "OK" and sched != "scheduler HALTED" else "WARN"
    if ing == "STALE" and sched == "scheduler on":
        level = "FAIL"                               # it should be ingesting and is not
    line = (f"ephemeris {level} | db ok | ingestion {ing}, last success {_hm(st.get('last_success_at'))}"
            f" | {sched} | {mon}")
    return level, line
