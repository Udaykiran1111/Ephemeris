"""Controlled ingestion scheduler (one tick per invocation) — owner-specified, Step 8→9.

    venv\\Scripts\\python.exe -m pipeline.scheduler --once      # one tick: at most ONE request
    venv\\Scripts\\python.exe -m pipeline.scheduler --status    # print state and next due times

Rules
* Runs ONLY when the env var EPHEMERIS_SCHEDULER_ENABLED=true AND ingestion_scheduler.enabled = true
  AND the scheduler is not halted. Both switches are off by default (migration 008 creates it disabled).
* Jobs: 'active' every 3 h (never sooner than 2 h after the last attempt); 'fengyun-1c-debris',
  'cosmos-2251-debris', 'iridium-33-debris', 'planet' and SATCAT decay dates once per 24 h each.
* One tick runs at most one job = one HTTP request, through the staged pipeline only
  (pipeline.run.run_group / pipeline.celestrak_satcat.run_satcat), each with its own 2-h guard.
  No retries. Legacy loaders are never used. Alerts are never read or written.
* Stop rules: HTTP 429, a non-"not updated" 403, or any 5xx ends the tick (it is already recorded in
  ingestion_runs by the pipeline). 403/429 also HALT the scheduler (halted_at/halted_reason) until the
  owner clears it; 5xx does not halt, the next due time applies. CelesTrak's "has not updated" 403 is
  'not_modified' (normal) and does not stop anything.
* Interrupted runs (added after the 2026-11-24 22:32 IST tick was killed mid-write): a stage still
  'running' STUCK_AFTER (30 min) after it started is marked 'failed' by a guarded update (only rows that
  are still 'running' and older than the cut-off; the exact rows are listed first). Recovery runs at the
  start of an enabled tick, or by hand: `--recover-stuck` (dry run) / `--recover-stuck --apply`.
  A failed row never counts as a success (status only reads successful normalize stages).
* Next due: a run counts as complete only if its normalize stage succeeded or CelesTrak answered "not
  updated". An incomplete / failed / interrupted run is retried after MIN_GAP (2 h), never the longer
  job interval.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

ENV_SWITCH = "EPHEMERIS_SCHEDULER_ENABLED"
MIN_GAP = timedelta(hours=2)
STUCK_AFTER = timedelta(minutes=30)
DB_CONNECT_TIMEOUT_SEC = 15
EXIT_DB_UNREACHABLE = 3


def db_unreachable_message(exc: BaseException, now: datetime) -> str:
    """One line for the tick log when the database cannot be reached. No traceback, no DSN
    (asyncpg errors can echo connection parameters), so only the exception type is shown."""
    return (f"tick skipped {now:%Y-%m-%d %H:%M:%S} UTC: database unreachable ({type(exc).__name__}); "
            "no request made, nothing recorded. Is Docker / the ephemeris1-db container running?")


INTERRUPTED_MESSAGE = ("interrupted: stage still 'running' {minutes} min after it started (process ended "
                       "before completion); marked failed by the scheduler's stuck-run recovery")


@dataclass(frozen=True)
class Job:
    name: str              # feed_group in ingestion_runs
    kind: str              # 'group' | 'satcat'
    every: timedelta


JOBS: tuple[Job, ...] = (
    Job("active", "group", timedelta(hours=3)),
    Job("fengyun-1c-debris", "group", timedelta(hours=24)),
    Job("cosmos-2251-debris", "group", timedelta(hours=24)),
    Job("iridium-33-debris", "group", timedelta(hours=24)),
    Job("planet", "group", timedelta(hours=24)),
    Job("satcat", "satcat", timedelta(hours=24)),
)
HALTING_HTTP = (403, 429)


def env_enabled(environ: dict | None = None) -> bool:
    return (environ if environ is not None else os.environ).get(ENV_SWITCH, "").strip().lower() == "true"


def next_due(job: Job, last_attempt: dict | datetime | None) -> datetime | None:
    """None = never attempted (due now). `last_attempt` is {'at': datetime, 'ok': bool}; a bare datetime
    is treated as a completed attempt. Incomplete/failed attempts retry after MIN_GAP only."""
    if last_attempt is None:
        return None
    if isinstance(last_attempt, datetime):
        last_attempt = {"at": last_attempt, "ok": True}
    gap = max(job.every, MIN_GAP) if last_attempt.get("ok") else MIN_GAP
    return last_attempt["at"] + gap


def plan_tick(now: datetime, last_attempts: dict[str, dict | datetime | None], *, env_on: bool,
              db_row: dict | None) -> dict:
    """Pure decision for one tick: which (single) job to run, or why nothing runs."""
    due = {j.name: next_due(j, last_attempts.get(j.name)) for j in JOBS}
    state = {"env_enabled": env_on, "db_enabled": bool(db_row and db_row.get("enabled")),
             "halted_at": db_row.get("halted_at") if db_row else None,
             "halted_reason": db_row.get("halted_reason") if db_row else None,
             "next_due": {k: (v.isoformat() if v else "now") for k, v in due.items()}}
    if db_row is None:
        return {**state, "action": "disabled", "reason": "ingestion_scheduler table missing (migration 008 not applied)"}
    if not env_on:
        return {**state, "action": "disabled", "reason": f"kill switch: {ENV_SWITCH} is not 'true'"}
    if not db_row.get("enabled"):
        return {**state, "action": "disabled", "reason": "kill switch: ingestion_scheduler.enabled is false"}
    if db_row.get("halted_at"):
        return {**state, "action": "halted", "reason": db_row.get("halted_reason") or "halted"}
    ready = [j for j in JOBS if due[j.name] is None or due[j.name] <= now]
    if not ready:
        return {**state, "action": "idle", "reason": "nothing due"}
    # 'active' first (it defines catalogue freshness), then the most overdue daily job.
    ready.sort(key=lambda j: (j.name != "active", due[j.name] or datetime.min.replace(tzinfo=timezone.utc)))
    return {**state, "action": "run", "job": ready[0].name, "kind": ready[0].kind, "reason": "due"}


async def read_state(conn: Any) -> dict | None:
    if not await conn.fetchval("SELECT to_regclass('public.ingestion_scheduler') IS NOT NULL"):
        return None
    row = await conn.fetchrow("SELECT enabled, halted_at, halted_reason, last_tick_at, last_tick_result "
                              "FROM ingestion_scheduler WHERE id = 1")
    return dict(row) if row else None


async def last_attempts(conn: Any) -> dict[str, dict | None]:
    """Latest fetch attempt per feed and whether that run completed (normalize success, or 'not_modified')."""
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (f.feed_group) f.feed_group, f.started_at AS at, f.status AS fetch_status,
               EXISTS (SELECT 1 FROM ingestion_runs n
                       WHERE n.run_id = f.run_id AND n.stage = 'normalize' AND n.status = 'success') AS normalized
        FROM ingestion_runs f
        WHERE f.stage = 'fetch' AND f.source = 'celestrak'
        ORDER BY f.feed_group, f.started_at DESC
        """
    )
    found = {r["feed_group"]: {"at": r["at"], "ok": bool(r["normalized"]) or r["fetch_status"] == "not_modified",
                               "fetch_status": r["fetch_status"]} for r in rows}
    return {j.name: found.get(j.name) for j in JOBS}


async def find_stuck_runs(conn: Any, now: datetime) -> list[dict]:
    rows = await conn.fetch(
        """SELECT id, run_id, stage, feed_group, status, started_at FROM ingestion_runs
           WHERE status = 'running' AND started_at < $1 ORDER BY id""", now - STUCK_AFTER)
    return [dict(r) for r in rows]


async def recover_stuck_runs(conn: Any, now: datetime, *, apply: bool) -> dict:
    """List stages stuck in 'running' for > STUCK_AFTER; with apply=True mark exactly those rows failed.
    Guarded: the UPDATE re-checks status = 'running' and the cut-off, so a stage that finished meanwhile
    is never overwritten."""
    stuck = await find_stuck_runs(conn, now)
    result = {"cutoff": (now - STUCK_AFTER).isoformat(), "rows": stuck, "applied": False, "updated_ids": []}
    if not apply or not stuck:
        return result
    updated = await conn.fetch(
        """UPDATE ingestion_runs
           SET status = 'failed', finished_at = $2,
               message = $3 || ' (started ' || to_char(started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') || ' UTC)'
           WHERE id = ANY($1::bigint[]) AND status = 'running' AND started_at < $4
           RETURNING id""",
        [r["id"] for r in stuck], now, INTERRUPTED_MESSAGE.format(minutes=int(STUCK_AFTER.total_seconds() // 60)),
        now - STUCK_AFTER)
    result.update(applied=True, updated_ids=[r["id"] for r in updated])
    return result


async def _record_tick(conn: Any, now: datetime, result: dict, halt_reason: str | None = None) -> None:
    await conn.execute(
        """UPDATE ingestion_scheduler SET last_tick_at = $1, last_tick_result = $2::jsonb,
               halted_at = CASE WHEN $3::text IS NULL THEN halted_at ELSE $1 END,
               halted_reason = COALESCE($3::text, halted_reason)
           WHERE id = 1""",
        now, json.dumps(result, default=str), halt_reason)


async def run_tick(conn: Any, http_client: Any, *, now: datetime | None = None,
                   environ: dict | None = None) -> dict:
    """One tick. Returns the decision plus the job outcome (if a job ran)."""
    now = now or datetime.now(timezone.utc)
    env_on, db_row = env_enabled(environ), await read_state(conn)
    gate = plan_tick(now, {j.name: None for j in JOBS}, env_on=env_on, db_row=db_row)
    if gate["action"] in ("disabled", "halted"):
        return gate                                  # paused: no request and no ledger writes
    # Recover interrupted stages first (listed in the tick output before/with the update), so a killed run
    # can neither look in progress forever nor hold back the next attempt.
    recovery = await recover_stuck_runs(conn, now, apply=True)
    decision = plan_tick(now, await last_attempts(conn), env_on=env_on, db_row=db_row)
    decision["recovered_stuck_runs"] = recovery
    if decision["action"] != "run":
        if recovery["updated_ids"]:
            await _record_tick(conn, now, {"job": None, "recovered_stuck_run_ids": recovery["updated_ids"]})
        return decision

    from pipeline import celestrak_satcat
    from pipeline.run import run_group

    job = decision["job"]
    if decision["kind"] == "satcat":
        out = await celestrak_satcat.run_satcat(conn, http_client, now=now, raw_dir=celestrak_satcat.RAW_DIR)
        status, http_status = out.get("status"), out.get("http_status")
        outcome = {k: v for k, v in out.items() if k != "newly_decayed_norads"}
    else:
        res = await run_group(conn, http_client, job, now=now)
        status = res.fetch_status
        http_status = await conn.fetchval(
            "SELECT http_status FROM ingestion_runs WHERE stage = 'fetch' AND feed_group = $1 "
            "ORDER BY started_at DESC LIMIT 1", job)
        outcome = {"fetch_status": status, "records_valid": res.records_valid, "rows_inserted": res.rows_inserted,
                   "skipped_reason": res.skipped_reason}
    halt = None
    stopped = False
    if status == "http_error" and http_status is not None:
        if http_status in HALTING_HTTP:
            halt = f"HTTP {http_status} on '{job}' at {now.isoformat()}; owner must clear halted_at to resume"
            stopped = True
        elif http_status >= 500:
            stopped = True
    result = {**decision, "outcome": outcome, "http_status": http_status, "stopped": stopped, "halted": bool(halt)}
    await _record_tick(conn, now, {"job": job, "status": status, "http_status": http_status,
                                   "stopped": stopped, "halted": bool(halt),
                                   "recovered_stuck_run_ids": recovery["updated_ids"]}, halt)
    return result


async def _main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--once", action="store_true", help="run one tick (at most one request)")
    g.add_argument("--status", action="store_true", help="print scheduler state; no request")
    g.add_argument("--recover-stuck", action="store_true",
                   help="list stages stuck in 'running' > 30 min (dry run); add --apply to mark them failed")
    ap.add_argument("--apply", action="store_true", help="with --recover-stuck: perform the guarded update")
    args = ap.parse_args(argv)
    if args.apply and not args.recover_stuck:
        ap.error("--apply is only valid with --recover-stuck")

    import asyncpg
    from backend.config import load_settings
    try:
        conn = await asyncio.wait_for(asyncpg.connect(load_settings().database_url), timeout=DB_CONNECT_TIMEOUT_SEC)
    except Exception as exc:                       # DB down (e.g. Docker not started yet after a boot)
        print(db_unreachable_message(exc, datetime.now(timezone.utc)))
        return EXIT_DB_UNREACHABLE
    try:
        now = datetime.now(timezone.utc)
        if args.status:
            d = plan_tick(now, await last_attempts(conn), env_on=env_enabled(), db_row=await read_state(conn))
            d["stuck_runs"] = await find_stuck_runs(conn, now)
            print(json.dumps(d, indent=1, default=str))
            return 0
        if args.recover_stuck:
            res = await recover_stuck_runs(conn, now, apply=args.apply)
            print(("APPLIED" if args.apply else "DRY RUN (nothing changed; add --apply)") +
                  f": {len(res['rows'])} stage(s) still 'running' and started before {res['cutoff']}")
            for r in res["rows"]:
                print(f"  id {r['id']}  {r['stage']:<9} {r['feed_group']:<20} started {r['started_at']}  run {r['run_id']}")
            if args.apply:
                print(f"  marked failed: {res['updated_ids']}")
            return 0
        import httpx
        async with httpx.AsyncClient() as http_client:
            res = await run_tick(conn, http_client)
        print(json.dumps(res, indent=1, default=str))
        return 2 if res.get("stopped") else 0
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
