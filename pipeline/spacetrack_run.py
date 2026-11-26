"""Space-Track GP run: fetch -> validate -> (dry run: merge plan only | write). Step 15/16.

Only the single-object form is exposed (`--norad`); the full-catalogue pull is not wired until the owner
approves it. A dry run writes ledger rows only (fetch + validate, with the merge plan in `detail`) and
never touches tle_history or entities.

    python -m pipeline.run --spacetrack-gp --norad 25544 --dry-run
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from pipeline import normalize_omm, runs, spacetrack_client as st, spacetrack_gp

SOURCE = "space-track"
LEDGER_STATUS = {"success": "success", "empty": "empty", "parse_error": "parse_error",
                 "http_error": "http_error", "login_failed": "http_error", "failed": "failed"}


def feed_group_for(norad_id: int | None) -> str:
    return "spacetrack-gp" if norad_id is None else f"spacetrack-gp:{int(norad_id)}"


async def last_gp_query_at(conn: Any) -> datetime | None:
    """Any Space-Track GP fetch attempt (all outcomes) counts for the once-per-hour rule."""
    return await conn.fetchval(
        "SELECT max(started_at) FROM ingestion_runs WHERE stage = 'fetch' AND source = 'space-track'")


async def run_spacetrack_gp(conn: Any, http_client: Any, *, norad_id: int | None, dry_run: bool,
                            now: datetime | None = None, environ: Mapping[str, str] | None = None) -> dict:
    if norad_id is None:
        return {"status": "refused", "message": "full-catalogue pull not approved; use --norad"}
    if not dry_run:
        return {"status": "refused", "message": "writing Space-Track rows needs migration 010 and the "
                                                "private-data boundary live, and owner approval"}
    now = now or datetime.now(timezone.utc)
    path = st.gp_single_path(norad_id)
    group = feed_group_for(norad_id)

    # Every refusal (kill switch, timing, credentials) is decided before any connection and without a ledger row.
    if not st.enabled(environ):
        return {"status": "disabled", "message": f"kill switch: {st.ENV_ENABLED} is not 'true'"}
    last = await last_gp_query_at(conn)
    try:
        st.check_timing(now, last)
    except st.TimingRefused as exc:
        return {"status": "refused", "message": f"timing guard: {exc}"}

    run_id = runs.new_run_id()
    sid = await runs.start_stage(conn, run_id=run_id, stage="fetch", feed_group=group,
                                 request_url=st.BASE_URL + path, source=SOURCE)
    res = await st.fetch_gp(http_client, path=path, now=now, last_gp_query_at=last, environ=environ)
    detail = {"calls": res.calls, "bytes": res.bytes, "dry_run": True, "halt": res.halt}
    await runs.finish_stage(conn, sid, status=LEDGER_STATUS.get(res.status, "failed"), http_status=res.http_status,
                            records_received=len(res.records), message=res.message, detail=detail)
    out = {"status": res.status, "halt": res.halt, "http_status": res.http_status, "ledger_fetch_id": sid,
           "calls": res.calls, "message": res.message, "records_received": len(res.records)}
    if res.status != "success":
        return out

    sid2 = await runs.start_stage(conn, run_id=run_id, stage="validate", feed_group=group, source=SOURCE)
    report = normalize_omm.validate_records(res.records, now=now)
    known, existing = await spacetrack_gp.load_merge_inputs(conn, report.valid)       # read-only
    plan = spacetrack_gp.plan_merge(report.valid, known, existing)
    v = report.valid[0] if report.valid else None
    summary = None
    if v is not None:
        latest = await conn.fetchrow(
            "SELECT t.epoch, t.source FROM tle_history_usable t JOIN entities e ON e.id = t.entity_id "
            "WHERE e.norad_id = $1 ORDER BY t.epoch DESC LIMIT 1", v.norad_id)
        summary = {"norad_id": v.norad_id, "name": v.name, "epoch": v.epoch.isoformat(),
                   "our_latest_epoch": latest["epoch"].isoformat() if latest else None,
                   "our_latest_source": latest["source"] if latest else None,
                   "space_track_minus_ours_h": round((v.epoch - latest["epoch"]).total_seconds() / 3600, 2)
                   if latest else None}
    await runs.finish_stage(conn, sid2, status="success" if report.valid else "failed",
                            records_received=len(res.records), records_valid=len(report.valid),
                            records_rejected=len(report.rejected), newest_epoch=report.newest_epoch,
                            detail={"dry_run": True, "rejected_sample": report.rejected[:5],
                                    "would_write": plan.detail(), "object": summary})
    out.update({"ledger_validate_id": sid2, "records_valid": len(report.valid), "rejected": report.rejected[:5],
                "would_write": plan.detail(), "object": summary, "tle_history_rows_written": 0})
    return out
