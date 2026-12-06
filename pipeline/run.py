"""Staged ingestion pipeline: fetch -> validate -> normalize (one ledger row each).

Manual, one group per invocation. Nothing here is scheduled; the API never
starts it (backend.main keeps INGESTION_POLLING_ENABLED = False).

    venv\\Scripts\\python.exe -m pipeline.run --group stations
    venv\\Scripts\\python.exe -m pipeline.run --status
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from pipeline import celestrak_omm, normalize_omm, runs
from pipeline.status import get_ingestion_status

MIN_FETCH_INTERVAL = timedelta(hours=2)


@dataclass
class PipelineOutcome:
    group: str
    fetch_status: str
    records_received: int = 0
    records_valid: int = 0
    records_rejected: int = 0
    rows_inserted: int = 0
    newest_epoch: datetime | None = None
    skipped_reason: str | None = None
    duplicates_republished: int = 0


async def run_group(conn: Any, http_client: Any, group: str, *,
                    now: datetime | None = None, respect_interval: bool = True) -> PipelineOutcome:
    now = now or datetime.now(timezone.utc)
    url = celestrak_omm.feed_url(group)          # named group or 'intdes:<yyyy-nnn>'

    if respect_interval:
        last = await runs.last_fetch_attempt(conn, group)
        if last is not None and now - last < MIN_FETCH_INTERVAL:
            return PipelineOutcome(group, "skipped",
                                   skipped_reason=f"last fetch attempt {last.isoformat()} is < 2 h ago")

    run_id = runs.new_run_id()

    # Stage 1: fetch
    sid = await runs.start_stage(conn, run_id=run_id, stage="fetch", feed_group=group, request_url=url)
    fetched = await celestrak_omm.fetch_group(http_client, group)
    await runs.finish_stage(conn, sid, status=fetched.status, http_status=fetched.http_status,
                            records_received=len(fetched.records), message=fetched.message)
    if fetched.status != "success":
        return PipelineOutcome(group, fetched.status)

    # Stage 2: validate
    sid = await runs.start_stage(conn, run_id=run_id, stage="validate", feed_group=group)
    report = normalize_omm.validate_records(fetched.records, now=now)
    v_status = "success" if report.valid else "failed"
    await runs.finish_stage(
        conn, sid, status=v_status, records_received=len(fetched.records),
        records_valid=len(report.valid), records_rejected=len(report.rejected),
        newest_epoch=report.newest_epoch,
        detail={"rejected_sample": report.rejected[:20], "duplicates_in_feed": report.duplicates_in_feed,
                "duplicates_republished_in_feed": report.duplicates_republished},
    )
    out = PipelineOutcome(group, "success", len(fetched.records), len(report.valid),
                          len(report.rejected), 0, report.newest_epoch)
    if not report.valid:
        return out

    # Stage 3: normalize (write)
    sid = await runs.start_stage(conn, run_id=run_id, stage="normalize", feed_group=group)
    try:
        write_stats: dict = {}
        out.rows_inserted = await normalize_omm.write_validated(conn, report.valid, stats=write_stats)
    except Exception as exc:
        await runs.finish_stage(conn, sid, status="failed", records_valid=len(report.valid),
                                message=f"{type(exc).__name__}: {exc}"[:300])
        raise
    await runs.finish_stage(conn, sid, status="success", records_received=len(fetched.records),
                            records_valid=len(report.valid), records_rejected=len(report.rejected),
                            rows_inserted=out.rows_inserted, newest_epoch=report.newest_epoch,
                            detail={"duplicates_republished": report.duplicates_republished
                                    + write_stats.get("duplicates_republished", 0),
                                    "duplicates_republished_in_feed": report.duplicates_republished,
                                    "duplicates_republished_stored": write_stats.get("duplicates_republished", 0)})
    out.duplicates_republished = report.duplicates_republished + write_stats.get("duplicates_republished", 0)
    return out


async def _main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", choices=celestrak_omm.KNOWN_GROUPS)
    ap.add_argument("--status", action="store_true", help="print ingestion status and exit")
    ap.add_argument("--satcat", action="store_true",
                    help="one SATCAT request; updates entities.decay_date only (owner-approved runs only)")
    ap.add_argument("--keep-raw", action="store_true",
                    help="with --satcat: also save the fetched CSV under data/raw/satcat/ (sha256 in ingestion_runs)")
    ap.add_argument("--spacetrack-gp", action="store_true",
                    help="Space-Track GP for one object (needs --norad and --dry-run; see pipeline/spacetrack_run.py)")
    ap.add_argument("--norad", type=int, help="with --spacetrack-gp: the one NORAD id to query")
    ap.add_argument("--dry-run", action="store_true", help="with --spacetrack-gp: ledger rows only, no element writes")
    args = ap.parse_args(argv)
    if sum(bool(x) for x in (args.group, args.status, args.satcat, args.spacetrack_gp)) != 1:
        ap.error("give exactly one of --group, --satcat, --spacetrack-gp or --status")

    import asyncpg
    from backend.config import load_settings
    conn = await asyncpg.connect(load_settings().database_url)
    try:
        if args.status:
            st = await get_ingestion_status(conn)
            print(f"ingestion status: {st['state']}")
            for r in st["reasons"]:
                print(f"  - {r}")
            return 0
        import httpx
        if args.spacetrack_gp:
            import json
            from pipeline.spacetrack_run import run_spacetrack_gp
            async with httpx.AsyncClient() as http_client:
                res = await run_spacetrack_gp(conn, http_client, norad_id=args.norad, dry_run=args.dry_run)
            print(json.dumps(res, indent=1, default=str))
            return 0 if res["status"] == "success" else 2
        if args.satcat:
            from pipeline import celestrak_satcat
            async with httpx.AsyncClient() as http_client:
                res = await celestrak_satcat.run_satcat(
                    conn, http_client, raw_dir=celestrak_satcat.RAW_DIR if args.keep_raw else None)
            print({k: v for k, v in res.items() if k != "newly_decayed_norads"})
            return 0 if res["status"] in ("success", "skipped") else 2
        async with httpx.AsyncClient() as http_client:
            out = await run_group(conn, http_client, args.group)
        print(out)
        st = await get_ingestion_status(conn)
        print(f"ingestion status now: {st['state']} {st['reasons']}")
        return 0 if out.fetch_status in ("success", "not_modified", "skipped") else 2
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
