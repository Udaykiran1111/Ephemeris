"""Alert monitors as a separate one-shot process (the API never starts them).

    python -m backend.monitors --once                 run the jobs that are due, then exit
    python -m backend.monitors --once --force         run both jobs now, ignoring the intervals
    python -m backend.monitors --once --only anomaly  one job (anomaly | conjunction)
    python -m backend.monitors --status               print the switches and the last runs; changes nothing

Run it from a timer (systemd on the VM, Task Scheduler on the laptop), e.g. every 30 min; each job runs only
when due (anomaly every 12 h, conjunction every 6 h, from the ledger). Every run that gets past the kill
switches writes one `monitor_runs` row (migration 013): start/end UTC, status, alerts written, per-job counts.

Kill switches (both must allow a run; checked at the start of every run):
  * env  EPHEMERIS_MONITORS_ENABLED=true   (backend/.env or the environment; default false)
  * DB   monitor_control.enabled = true    (created false by 013; immediate)
Overlap: a Postgres advisory lock; a second run while one holds it exits with code 2 and writes nothing.

Exit codes: 0 ran or skipped cleanly (switch off / nothing due) · 1 a job failed (ledger row 'failed')
            2 another run holds the lock · 3 migration 013 is not applied (nothing run).

Output is TLE-based screening, not operational; no collision probability (backend.alerting.severity).
Reads element sets only through the shared scope (backend.data_scope), like the API.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

ENV_SWITCH = "EPHEMERIS_MONITORS_ENABLED"
LOCK_KEY = 7_013_001                                  # pg advisory lock id for the monitor process
JOB_INTERVALS = {"anomaly": timedelta(hours=12), "conjunction": timedelta(hours=6)}
ACTIVE_WINDOW = timedelta(hours=24)                  # footer: "last run" shown when a run succeeded within this

EXIT_OK, EXIT_FAILED, EXIT_LOCKED, EXIT_NOT_INSTALLED = 0, 1, 2, 3

INSTALLED_SQL = ("SELECT count(*) = 2 FROM pg_tables WHERE schemaname = 'public' "
                 "AND tablename IN ('monitor_runs', 'monitor_control')")
LAST_JOB_SQL = """
SELECT max(finished_at) FROM monitor_runs
WHERE status = 'success' AND $1 = ANY(jobs)
"""
LAST_RUN_SQL = """
SELECT id, finished_at, alerts_written, jobs FROM monitor_runs
WHERE status = 'success' ORDER BY finished_at DESC LIMIT 1
"""


def env_enabled(environ=None) -> bool:
    return (os.environ if environ is None else environ).get(ENV_SWITCH, "false").strip().lower() in ("true", "1", "yes")


def due_jobs(last_by_job: dict[str, datetime | None], now: datetime, *, only: str | None, force: bool) -> list[str]:
    jobs = [only] if only else list(JOB_INTERVALS)
    if force:
        return jobs
    return [j for j in jobs if last_by_job.get(j) is None or now - last_by_job[j] >= JOB_INTERVALS[j]]


async def _run_anomaly(conn: Any) -> dict:
    from backend.anomaly import check_orbit_decay_and_maneuvers
    stats: dict = {}
    written = await check_orbit_decay_and_maneuvers(conn, stats=stats)
    return {"written": written, **stats}


async def _run_conjunction(conn: Any) -> dict:
    from backend.conjunction import check_conjunctions, watchlist_query
    sql, args = watchlist_query()
    ids = [r["id"] for r in await conn.fetch(sql, *args)]
    if len(ids) < 2:
        return {"written": 0, "watchlist": len(ids), "skipped": "watchlist too small"}
    return {"written": await check_conjunctions(conn, ids), "watchlist": len(ids),
            "pairs": len(ids) * (len(ids) - 1) // 2}


JOBS = {"anomaly": _run_anomaly, "conjunction": _run_conjunction}


async def run_once(conn: Any, *, only: str | None = None, force: bool = False, environ=None,
                   now: datetime | None = None, log=print) -> int:
    """One monitor run on an open connection. Returns the exit code."""
    if not env_enabled(environ):
        log(f"[monitors] {ENV_SWITCH} is not true: nothing run.")
        return EXIT_OK
    if not await conn.fetchval(INSTALLED_SQL):
        log("[monitors] migration 013 (monitor_runs, monitor_control) is not applied: nothing run.")
        return EXIT_NOT_INSTALLED
    if not await conn.fetchval("SELECT enabled FROM monitor_control WHERE id = 1"):
        log("[monitors] monitor_control.enabled is false (database kill switch): nothing run.")
        return EXIT_OK
    if not await conn.fetchval("SELECT pg_try_advisory_lock($1)", LOCK_KEY):
        log("[monitors] another monitor run holds the lock: nothing run.")
        return EXIT_LOCKED
    try:
        from backend import data_scope
        await data_scope.initialise(conn)                 # shared-scope views, as in the API (raises if unsafe)
        now = now or datetime.now(timezone.utc)
        last = {j: await conn.fetchval(LAST_JOB_SQL, j) for j in JOB_INTERVALS}
        jobs = due_jobs(last, now, only=only, force=force)
        run_id = uuid.uuid4()
        row_id = await conn.fetchval(
            "INSERT INTO monitor_runs (run_id, started_at, status, host, pid) VALUES ($1, $2, 'running', $3, $4) "
            "RETURNING id", run_id, now, socket.gethostname()[:64], os.getpid())
        if not jobs:
            detail = {"skipped": "nothing due", "last": {j: (t.isoformat() if t else None) for j, t in last.items()}}
            await conn.execute("UPDATE monitor_runs SET finished_at = now(), status = 'skipped', detail = $2::jsonb "
                               "WHERE id = $1", row_id, json.dumps(detail))
            log(f"[monitors] run {row_id}: nothing due ({detail['last']}).")
            return EXIT_OK
        detail: dict = {}
        total = 0
        try:
            for job in jobs:
                t0 = time.perf_counter()
                out = await JOBS[job](conn)
                out["seconds"] = round(time.perf_counter() - t0, 2)
                detail[job] = out
                total += int(out.get("written") or 0)
        except Exception as exc:                          # one ledger row says what failed; exit code 1
            detail["error"] = f"{type(exc).__name__}: {exc}"[:500]
            await conn.execute("UPDATE monitor_runs SET finished_at = now(), status = 'failed', jobs = $2, "
                               "alerts_written = $3, detail = $4::jsonb WHERE id = $1",
                               row_id, list(detail.keys() - {"error"}), total, json.dumps(detail, default=str))
            log(f"[monitors] run {row_id} FAILED: {detail['error']}")
            return EXIT_FAILED
        await conn.execute("UPDATE monitor_runs SET finished_at = now(), status = 'success', jobs = $2, "
                           "alerts_written = $3, detail = $4::jsonb WHERE id = $1",
                           row_id, jobs, total, json.dumps(detail, default=str))
        log(f"[monitors] run {row_id} ok: jobs {jobs}, alerts written {total}.")
        return EXIT_OK
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", LOCK_KEY)


async def status(conn: Any, environ=None) -> dict:
    out: dict = {"env_switch": env_enabled(environ), "installed": bool(await conn.fetchval(INSTALLED_SQL))}
    if out["installed"]:
        out["db_switch"] = bool(await conn.fetchval("SELECT enabled FROM monitor_control WHERE id = 1"))
        out["last_by_job"] = {j: await conn.fetchval(LAST_JOB_SQL, j) for j in JOB_INTERVALS}
        out["last_runs"] = [dict(r) for r in await conn.fetch(
            "SELECT id, started_at, finished_at, status, jobs, alerts_written FROM monitor_runs "
            "ORDER BY id DESC LIMIT 5")]
    return out


async def _main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="run the due jobs once, then exit")
    mode.add_argument("--status", action="store_true", help="print switches and recent runs; changes nothing")
    ap.add_argument("--only", choices=sorted(JOBS))
    ap.add_argument("--force", action="store_true", help="run now, ignoring the job intervals")
    args = ap.parse_args(argv)

    import asyncpg
    from backend.config import load_settings
    conn = await asyncpg.connect(load_settings().database_url)
    try:
        if args.status:
            print(json.dumps(await status(conn), default=str, indent=1))
            return EXIT_OK
        return await run_once(conn, only=args.only, force=args.force)
    finally:
        await conn.close()


def main() -> None:
    sys.exit(asyncio.run(_main(sys.argv[1:])))


if __name__ == "__main__":
    main()
