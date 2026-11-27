"""Step 17: read-only coverage snapshot for the per-launch fetch (no network, no writes).

    venv\\Scripts\\python.exe -m tools.scheduler.launch_coverage --out logs/step17_coverage_<label>.json

Per launch: how many of the Step 13 "outside our feeds" objects (14,854 ids) it holds and how many now
have a shared element set; the same over all 14,854; row counts of entities / tle_history; the newest
ledger id; the launch ledger rows. Compare two snapshots to see what a tick added.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.scheduler.launch_dry_run import BUCKET, IDS_FILE, read_live


async def totals() -> dict:
    import asyncpg

    from backend.config import load_settings
    ids = json.loads(IDS_FILE.read_text(encoding="utf-8"))["members"][BUCKET]
    conn = await asyncpg.connect(load_settings().database_url, timeout=20,
                                 server_settings={"default_transaction_read_only": "on"})
    try:
        return {
            "read_only": await conn.fetchval("SHOW transaction_read_only"),
            "outside_with_shared_elements": await conn.fetchval(
                """SELECT count(*) FROM entities e WHERE e.norad_id = ANY($1::int[])
                   AND EXISTS (SELECT 1 FROM tle_history_shared t WHERE t.entity_id = e.id)""", ids),
            "entities": await conn.fetchval("SELECT count(*) FROM entities"),
            "tle_history": await conn.fetchval("SELECT count(*) FROM tle_history"),
            "tle_history_celestrak": await conn.fetchval("SELECT count(*) FROM tle_history WHERE source = 'celestrak'"),
            "tle_history_not_celestrak": await conn.fetchval(
                "SELECT count(*) FROM tle_history WHERE source IS DISTINCT FROM 'celestrak'"),
            "ingestion_runs_max_id": await conn.fetchval("SELECT max(id) FROM ingestion_runs"),
            "launch_ledger": [dict(r) for r in await conn.fetch(
                """SELECT id, run_id::text, stage, feed_group, status, http_status, records_received, records_valid,
                          records_rejected, rows_inserted, newest_epoch, request_url, message, started_at, finished_at
                   FROM ingestion_runs WHERE feed_group LIKE 'intdes:%' ORDER BY id""")],
        }
    finally:
        await conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    out = {"at_utc": datetime.now(timezone.utc).isoformat(), **asyncio.run(totals())}
    live = asyncio.run(read_live())
    out["launches"], out["scheduler_state"] = live["launches"], live["state"]
    text = json.dumps(out, indent=2, default=str)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
