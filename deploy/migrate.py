"""Fresh-install and upgrade migration runner (replaces the docker-entrypoint-initdb path that stopped at 008).

    python -m deploy.migrate status            list applied / pending versions; changes nothing
    python -m deploy.migrate up                apply every pending version in order (default target: the newest)
    python -m deploy.migrate up --target 012   stop after 012

Works on three kinds of database:
  * empty          applies 001 (db/schema.sql), 002, 003 ... 015 in order;
  * restored seed  (schema_migrations already lists 003 ... 012): records 001/002 as the pre-ledger baseline and
                   applies only what is missing (013 and 014 on the new VM);
  * up to date     does nothing (idempotent).
A database that has tables but no schema_migrations (older than 003) is refused: bring it to 003 by hand first.

Every version is applied once, in its own transaction (the files carry BEGIN/COMMIT and their own guards), and is
recorded in schema_migrations (003+ record themselves; the runner records 001 and 002). A Postgres advisory lock
keeps two runners apart. The one-time DATA actions in db/migrations (003b_quarantine_*, 00x_data_*) are never run
here: they were live clean-ups whose results travel in the seed.
Never point this at the laptop's live database without the standing-rule dump and approval.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIG = ROOT / "db" / "migrations"
LOCK_KEY = 7_013_002

# (version, file, description). Order is the order of application. Schema migrations only.
MIGRATIONS: list[tuple[str, Path, str]] = [
    ("001", ROOT / "db" / "schema.sql", "base schema (db/schema.sql)"),
    ("002", MIG / "002_add_satcat_columns.sql", "SATCAT columns and satcat_staging"),
    ("003", MIG / "003_omm_elements_and_ingestion_runs.sql", ""),
    ("003b", MIG / "003b_element_set_quarantine.sql", ""),
    ("004", MIG / "004_alert_severity_and_lifecycle.sql", ""),
    ("005", MIG / "005_suppress_reason_synthetic.sql", ""),
    ("006", MIG / "006_suppress_reason_invalid_elements.sql", ""),
    ("007", MIG / "007_plan_trajectories_and_screens.sql", ""),
    ("008", MIG / "008_ingestion_scheduler.sql", ""),
    ("009", MIG / "009_satcat_status_columns.sql", ""),
    ("010", MIG / "010_private_data_boundary.sql", ""),
    ("011", MIG / "011_plan_sweep_runs.sql", ""),
    ("012", MIG / "012_storage_trims.sql", ""),
    ("013", MIG / "013_monitor_runs.sql", ""),
    ("014", MIG / "014_user_accounts.sql", ""),
    ("015", MIG / "015_visitor_alert_marks.sql", ""),
]
SELF_RECORDING_FROM = "003"          # 003 and later insert their own schema_migrations row
LEDGER_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    description TEXT NOT NULL
)"""


class MigrationError(RuntimeError):
    pass


def versions() -> list[str]:
    return [v for v, _, _ in MIGRATIONS]


def plan(applied: set[str], target: str | None = None) -> list[str]:
    """Pending versions, in order, up to and including target. Pure."""
    order = versions()
    if target is not None and target not in order:
        raise MigrationError(f"unknown target {target!r}; known: {', '.join(order)}")
    stop = order.index(target) if target else len(order) - 1
    pending = [v for v in order[:stop + 1] if v not in applied]
    # A gap (pending version older than an applied one) means an unknown history: refuse rather than guess.
    newest_applied = max((order.index(v) for v in applied if v in order), default=-1)
    gaps = [v for v in pending if order.index(v) < newest_applied]
    if gaps:
        raise MigrationError(f"versions {', '.join(gaps)} are missing below applied version "
                             f"{order[newest_applied]}; refusing to apply out of order")
    return pending


async def applied_versions(conn) -> set[str]:
    if not await conn.fetchval("SELECT to_regclass('public.schema_migrations') IS NOT NULL"):
        return set()
    return {r["version"] for r in await conn.fetch("SELECT version FROM schema_migrations")}


async def baseline(conn, log=print) -> None:
    """Record 001/002 for a database whose ledger starts at 003 (every pre-existing deployment)."""
    has_tables = await conn.fetchval("SELECT to_regclass('public.entities') IS NOT NULL")
    applied = await applied_versions(conn)
    if has_tables and not applied:
        raise MigrationError("tables exist but schema_migrations does not: this database predates migration 003; "
                             "bring it to 003 by hand first (see docs/internal/PLAN_AND_STATE.md)")
    if "003" in applied:
        for v, _, desc in MIGRATIONS[:2]:
            if v not in applied:
                await conn.execute("INSERT INTO schema_migrations (version, description) VALUES ($1, $2) "
                                   "ON CONFLICT (version) DO NOTHING", v, desc + " (pre-ledger baseline)")
                log(f"[migrate] {v} recorded as baseline (its objects predate the ledger)")


async def up(conn, target: str | None = None, log=print) -> list[str]:
    if not await conn.fetchval("SELECT pg_try_advisory_lock($1)", LOCK_KEY):
        raise MigrationError("another migration runner holds the lock")
    try:
        await baseline(conn, log)
        pending = plan(await applied_versions(conn), target)
        if not pending:
            log("[migrate] up to date: nothing to apply")
            return []
        files = {v: (f, d) for v, f, d in MIGRATIONS}
        for v in pending:
            path, desc = files[v]
            log(f"[migrate] applying {v}: {path.relative_to(ROOT).as_posix()}")
            await conn.execute(path.read_text(encoding="utf-8"))
            if v < SELF_RECORDING_FROM:
                await conn.execute(LEDGER_SQL)
                await conn.execute("INSERT INTO schema_migrations (version, description) VALUES ($1, $2) "
                                   "ON CONFLICT (version) DO NOTHING", v, desc)
            if v not in await applied_versions(conn):
                raise MigrationError(f"{v} ran but did not record itself in schema_migrations")
        log(f"[migrate] applied {', '.join(pending)}")
        return pending
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", LOCK_KEY)


async def status(conn) -> dict:
    applied = await applied_versions(conn)
    base = {v for v, _, _ in MIGRATIONS[:2]} - applied if "003" in applied else set()
    return {"applied": [v for v in versions() if v in applied],
            "baseline": sorted(base),             # recorded (not run) by the next `up`
            "pending": [v for v in versions() if v not in applied and v not in base],
            "unknown_in_ledger": sorted(applied - set(versions()))}


async def _main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["status", "up"])
    ap.add_argument("--target", help="last version to apply (default: newest)")
    ap.add_argument("--database-url", help="default: DATABASE_URL")
    args = ap.parse_args(argv)
    import os
    import asyncpg
    url = args.database_url or os.environ.get("DATABASE_URL")
    if not url:
        print("[migrate] DATABASE_URL is not set", file=sys.stderr)
        return 2
    conn = await asyncpg.connect(url)
    try:
        if args.command == "status":
            s = await status(conn)
            print(f"[migrate] applied: {' '.join(s['applied']) or '-'}")
            if s["baseline"]:
                print(f"[migrate] baseline (recorded, not run, by `up`): {' '.join(s['baseline'])}")
            print(f"[migrate] pending: {' '.join(s['pending']) or '-'}")
            if s["unknown_in_ledger"]:
                print(f"[migrate] in the ledger but unknown here: {' '.join(s['unknown_in_ledger'])}")
            return 0
        await up(conn, args.target)
        return 0
    except MigrationError as exc:
        print(f"[migrate] REFUSED: {exc}", file=sys.stderr)
        return 1
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
