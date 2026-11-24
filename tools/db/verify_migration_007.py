"""Verify migration 007 against a real PostgreSQL database.

    venv\\Scripts\\python.exe tools/db/verify_migration_007.py --db ephemeris_scratch_007          # full check
    venv\\Scripts\\python.exe tools/db/verify_migration_007.py --db ephemeris --schema-only        # live: read-only

Full check (scratch only): inserts one synthetic trajectory, proves UPDATE / DELETE / TRUNCATE are
rejected by the trigger, inserts a screen result and reads it back through a NEW connection.
Refuses to run the full check against the live database name: rows there could never be removed.
"""
import argparse
import asyncio
import hashlib
import json
import os
import sys

sys.path.insert(0, os.getcwd())
import asyncpg  # noqa: E402

LIVE_DB = "ephemeris"
DSN = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/{db}"


async def schema_checks(conn) -> list[str]:
    problems = []
    for t in ("plan_trajectories", "plan_screen_results"):
        if not await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{t}"):
            problems.append(f"missing table {t}")
    triggers = {r["tgname"] for r in await conn.fetch(
        "SELECT tgname FROM pg_trigger WHERE tgrelid = 'plan_trajectories'::regclass AND NOT tgisinternal")}
    for t in ("plan_trajectories_no_update_delete", "plan_trajectories_no_truncate"):
        if t not in triggers:
            problems.append(f"missing trigger {t}")
    if not await conn.fetchval("SELECT 1 FROM schema_migrations WHERE version = '007'"):
        problems.append("schema_migrations has no 007 row")
    return problems


async def expect_error(conn, sql, *args) -> str:
    try:
        async with conn.transaction():
            await conn.execute(sql, *args)
    except asyncpg.PostgresError as exc:
        return f"rejected ({type(exc).__name__}: {str(exc).splitlines()[0][:90]})"
    raise AssertionError(f"NOT rejected: {sql}")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--schema-only", action="store_true")
    args = ap.parse_args()
    if args.db == LIVE_DB and not args.schema_only:
        print("refusing: full check writes immutable rows; use --schema-only on the live database")
        return 2
    conn = await asyncpg.connect(DSN.format(db=args.db))
    try:
        problems = await schema_checks(conn)
        print("schema:", "OK" if not problems else problems)
        if problems or args.schema_only:
            return 1 if problems else 0

        raw = b"CCSDS_OEM_VERS = 2.0\n...synthetic verification row...\n"
        sha = hashlib.sha256(raw).hexdigest()
        norm = {"reference_frame": "TEME", "points": [1, 2]}
        await conn.execute(
            """INSERT INTO plan_trajectories (sha256, source_format, raw_content, size_bytes, reference_frame,
                   reference_epoch_utc, state_count, normalized, created_by)
               VALUES ($1, 'OEM', $2, $3, 'TEME', now(), 2, $4::jsonb, 'verify_migration_007')
               ON CONFLICT (sha256) DO NOTHING""", sha, raw, len(raw), json.dumps(norm))
        print("insert trajectory: ok")
        print("UPDATE:", await expect_error(conn, "UPDATE plan_trajectories SET created_by = 'x' WHERE sha256 = $1", sha))
        print("DELETE:", await expect_error(conn, "DELETE FROM plan_trajectories WHERE sha256 = $1", sha))
        print("TRUNCATE:", await expect_error(conn, "TRUNCATE plan_trajectories CASCADE"))
        print("bad hash:", await expect_error(conn, """INSERT INTO plan_trajectories (sha256, source_format, raw_content,
              size_bytes, reference_frame, reference_epoch_utc, state_count, normalized)
              VALUES ('NOT-A-HASH', 'OEM', 'x', 1, 'TEME', now(), 2, '{}')"""))
        print("other frame:", await expect_error(conn, """INSERT INTO plan_trajectories (sha256, source_format, raw_content,
              size_bytes, reference_frame, reference_epoch_utc, state_count, normalized)
              VALUES ($1, 'OEM', 'x', 1, 'EME2000', now(), 2, '{}')""", "a" * 64))
        sid = await conn.fetchval(
            """INSERT INTO plan_screen_results (trajectory_sha256, verdict, launch_time_utc, catalogue_snapshot,
                   unresolved, unresolved_total, result, screening_model, created_by)
               VALUES ($1, 'CANNOT_SCREEN', now(), '{"feeds": {}}', '[]', 0, '{"outcome": "CANNOT_SCREEN"}', 'verify', 'verify')
               RETURNING id""", sha)
        print("bad verdict:", await expect_error(conn, """INSERT INTO plan_screen_results (trajectory_sha256, verdict,
              launch_time_utc, catalogue_snapshot, result, screening_model) VALUES ($1, 'SAFE', now(), '{}', '{}', 'x')""", sha))
    finally:
        await conn.close()
    conn2 = await asyncpg.connect(DSN.format(db=args.db))     # a new connection: nothing held in memory
    try:
        row = await conn2.fetchrow("SELECT verdict, result->>'outcome' AS o FROM plan_screen_results WHERE id = $1", sid)
        still = await conn2.fetchval("SELECT created_by FROM plan_trajectories WHERE sha256 = $1", sha)
        print(f"read back via new connection: screen {sid} verdict={row['verdict']} outcome={row['o']}; "
              f"trajectory created_by still {still!r}")
    finally:
        await conn2.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
