"""
Verify migration 011 (plan_sweep_runs) on the SCRATCH copy only. Refuses any other database.

    venv\\Scripts\\python.exe -m tools.db.verify_migration_011 --db ephemeris_scratch_011

Uses the real store code (backend/plan/sweep_store.py) and real sweep summaries from
frontend/dev-fixtures/ (read-only sweeps of SYNTHETIC trajectories). Prints sizes and checks; the
connection URL is never printed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

FIXTURES = Path("frontend/dev-fixtures")


@dataclass
class FakeJob:
    status: str
    kind: str
    scope: str
    result: dict | None
    error: str | None = None


def scratch_url(dbname: str) -> str:
    from backend.config import load_settings
    parts = urlsplit(load_settings().database_url)
    return urlunsplit(parts._replace(path="/" + dbname))


def meta_for(owner: str, summary: dict | None, i: int = 0) -> dict:
    w0 = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=i)
    return {"owner_user_id": owner, "name": f"SYNTHETIC verify {i}", "trajectory_sha256": "a" * 64,
            "synthetic": True, "window_start_utc": w0, "window_end_utc": w0 + timedelta(hours=2),
            "liftoff_times": 7201, "radius_model_name": "radius-v3", "radius_model": "radius-v3 (verify)",
            "max_element_age_days": 14.0, "element_snapshot_utc": "2026-11-26T14:30:31Z",
            "catalogue_snapshot": {"ingestion_state": "OK"}, "element_sources": {"celestrak": 19966}}


async def main_async(dbname: str) -> int:
    import asyncpg

    from backend.data_scope import OWNER, SHARED, ensure_exportable
    from backend.plan import sweep_store as st

    checks: list[tuple[str, bool, str]] = []
    def check(name, ok, detail=""):
        checks.append((name, bool(ok), str(detail)))

    conn = await asyncpg.connect(scratch_url(dbname), timeout=20)
    try:
        current = await conn.fetchval("SELECT current_database()")
        if current != dbname or not dbname.startswith("ephemeris_scratch"):
            print(f"REFUSED: connected to {current!r}, expected a scratch database")
            return 2
        check("table exists", await st.table_exists(conn))
        check("schema_migrations has 011", await conn.fetchval("SELECT count(*) FROM schema_migrations WHERE version='011'") == 1)

        fixtures = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("sweep_*.json"))}
        sizes = {}
        for name, summary in fixtures.items():
            saved = await st.save_sweep(conn, job=FakeJob("COMPLETED", "window", SHARED, summary), meta=meta_for("verify-a", summary))
            row = await conn.fetchrow("SELECT pg_column_size(t.*) AS row_bytes, octet_length(summary_gzip) AS gz, summary_bytes "
                                      "FROM plan_sweep_runs t WHERE id = $1", saved["id"])
            back = await st.get_sweep(conn, saved["id"], "verify-a", SHARED)
            check(f"round trip {name}", back["summary"] == json.loads(json.dumps(summary, default=str)))
            sizes[name] = {"summary_json_bytes": row["summary_bytes"], "summary_gzip_bytes": row["gz"],
                           "row_bytes_on_disk": row["row_bytes"], "liftoff_times": summary.get("liftoff_times")}
        # failed / cancelled rows carry no summary
        s = await st.save_sweep(conn, job=FakeJob("CANCELLED", "window", SHARED, None, "Cancelled by the user."),
                                meta=meta_for("verify-a", None, 99))
        check("cancelled row saved without summary", s["saved"])

        # retention: 25 inserts for one user keep the newest 20; another user's rows are untouched
        small = fixtures.get("sweep_cannot") or next(iter(fixtures.values()))
        ids = []
        for i in range(25):
            ids.append((await st.save_sweep(conn, job=FakeJob("COMPLETED", "window", SHARED, small), meta=meta_for("verify-b", small, i)))["id"])
        kept = [r["id"] for r in await conn.fetch("SELECT id FROM plan_sweep_runs WHERE owner_user_id='verify-b' ORDER BY id")]
        check("retention keeps 20", len(kept) == 20, len(kept))
        check("retention keeps the newest", kept == ids[-20:])
        check("other user untouched", await conn.fetchval("SELECT count(*) FROM plan_sweep_runs WHERE owner_user_id='verify-a'") == len(fixtures) + 1)

        # visibility
        a_id = await conn.fetchval("SELECT min(id) FROM plan_sweep_runs WHERE owner_user_id='verify-a'")
        check("other user gets nothing", await st.get_sweep(conn, a_id, "verify-b", SHARED) is None)
        check("list is per user", all(r["id"] in kept for r in await st.list_sweeps(conn, "verify-b", SHARED)))
        o = await st.save_sweep(conn, job=FakeJob("COMPLETED", "window", OWNER, small), meta=meta_for("owner", small))
        check("owner sweep hidden in shared scope", await st.get_sweep(conn, o["id"], "owner", SHARED) is None)
        owner_row = await st.get_sweep(conn, o["id"], "owner", OWNER)
        check("owner sweep visible in owner scope", owner_row is not None)
        try:
            ensure_exportable(owner_row)
            check("owner sweep export refused", False)
        except PermissionError:
            check("owner sweep export refused", True)
        shared_row = await st.get_sweep(conn, a_id, "verify-a", SHARED)
        try:
            ensure_exportable(shared_row)
            check("shared sweep exportable", True)
        except PermissionError:
            check("shared sweep exportable", False)

        # integrity
        try:
            await conn.execute("UPDATE plan_sweep_runs SET name = 'x' WHERE id = $1", a_id)
            check("update blocked", False)
        except asyncpg.RaiseError:
            check("update blocked", True)
        try:
            await conn.execute("INSERT INTO plan_sweep_runs (owner_user_id, status, kind, trajectory_sha256, synthetic, "
                               "window_start_utc, window_end_utc, radius_model_name, max_element_age_days) "
                               "VALUES ('x','COMPLETED','window',$1,true,now(),now(),'radius-v3',14)", "b" * 64)
            check("COMPLETED without summary refused", False)
        except asyncpg.CheckViolationError:
            check("COMPLETED without summary refused", True)
        try:
            await conn.execute("INSERT INTO plan_sweep_runs (owner_user_id, status, kind, trajectory_sha256, synthetic, "
                               "window_start_utc, window_end_utc, radius_model_name, max_element_age_days) "
                               "VALUES ('x','FAILED','window',$1,true,now(),now() - interval '1 h','radius-v3',14)", "b" * 64)
            check("inverted window refused", False)
        except asyncpg.CheckViolationError:
            check("inverted window refused", True)

        table_bytes = await conn.fetchval("SELECT pg_total_relation_size('plan_sweep_runs')")
        rows = await conn.fetchval("SELECT count(*) FROM plan_sweep_runs")
    finally:
        await conn.close()

    print(json.dumps({"database": dbname, "sizes": sizes, "table_bytes": table_bytes, "rows": rows,
                      "checks": [{"check": n, "ok": ok, "detail": d} for n, ok, d in checks]}, indent=2, default=str))
    return 0 if all(ok for _, ok, _ in checks) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    args = ap.parse_args(argv)
    if not args.db.startswith("ephemeris_scratch"):
        print("REFUSED: only ephemeris_scratch* databases")
        return 2
    return asyncio.run(main_async(args.db))


if __name__ == "__main__":
    sys.exit(main())
