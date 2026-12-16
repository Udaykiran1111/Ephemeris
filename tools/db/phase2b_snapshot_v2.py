"""Read-only Phase 2B catalogue snapshot, v2 (TLE + OMM aware).

Successor to docs/internal/audit_2026-11/phase2b_live_snapshot.py (preserved unchanged as
evidence). Differences: the latest element set per object is taken regardless
of format (v1 silently skipped OMM rows because it required line1/line2), SGP4
uses backend.elements.satrec_from_record, and OMM pipeline rejections plus the
ingestion status are reported from the ingestion_runs ledger.

Opens ONE REPEATABLE READ / READ ONLY transaction and always rolls it back.
Prints no DSN and no raw element text.

    venv\\Scripts\\python.exe tools\\db\\phase2b_snapshot_v2.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import asyncpg  # noqa: E402
from sgp4.api import jday  # noqa: E402

from backend.elements import ElementSetError, satrec_from_record  # noqa: E402
from pipeline.status import get_ingestion_status  # noqa: E402

LATEST_SQL = """
SELECT DISTINCT ON (e.id)
  th.id AS tle_id, e.id AS entity_id, e.norad_id, e.object_type, th.epoch,
  th.element_format, th.line1, th.line2, th.omm
FROM entities e JOIN tle_history th ON th.entity_id = e.id
{where}
ORDER BY e.id, th.epoch DESC
"""


def _json(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat()
    raise TypeError(type(v))


async def run(exclude_quarantine: bool) -> dict[str, Any]:
    from backend.config import load_settings
    conn = await asyncpg.connect(load_settings().database_url, timeout=20)
    try:
        tx = conn.transaction(isolation="repeatable_read", readonly=True)
        await tx.start()
        try:
            await conn.execute("SET LOCAL statement_timeout = '180s'")
            snapshot = await conn.fetchval("SELECT clock_timestamp()")
            out: dict[str, Any] = {
                "snapshot_utc": snapshot,
                "isolation": await conn.fetchval("SHOW transaction_isolation"),
                "read_only": await conn.fetchval("SHOW transaction_read_only"),
            }
            has_q = await conn.fetchval("SELECT to_regclass('public.element_set_quarantine') IS NOT NULL")
            where = ""
            if exclude_quarantine and has_q:
                where = "WHERE NOT EXISTS (SELECT 1 FROM element_set_quarantine q WHERE q.tle_history_id = th.id)"
                out["quarantine_rows"] = await conn.fetchval("SELECT count(*) FROM element_set_quarantine")
            out["quarantine_applied"] = bool(where)

            out["totals"] = dict(await conn.fetchrow(
                "SELECT (SELECT count(*) FROM entities) AS entities, (SELECT count(*) FROM tle_history) AS element_rows, "
                "(SELECT count(*) FROM tle_history WHERE element_format='OMM') AS omm_rows"))

            records = [dict(r) for r in await conn.fetch(LATEST_SQL.format(where=where))]
            jd, fr = jday(snapshot.year, snapshot.month, snapshot.day, snapshot.hour, snapshot.minute,
                          snapshot.second + snapshot.microsecond / 1e6)

            buckets = Counter()
            by_format = Counter()
            by_type: dict[str, Counter] = {}
            sgp4_codes = Counter()
            sgp4_by_format = Counter()
            sgp4_fail_ages = []
            sgp4_examples: list[dict] = []
            parse_fail = 0
            ages = []
            future = []
            for r in records:
                age = (snapshot - r["epoch"]).total_seconds() / 86400.0
                ages.append(age)
                by_format[r["element_format"]] += 1
                t = by_type.setdefault(r["object_type"] or "unknown", Counter())
                t["latest"] += 1
                if age < 0:
                    buckets["future"] += 1
                    future.append({"tle_id": r["tle_id"], "norad_id": r["norad_id"], "hours_ahead": round(-age * 24, 2)})
                for lim in (1, 3, 7, 14):
                    if 0 <= age <= lim:
                        buckets[f"fresh_le_{lim}d"] += 1
                if age > 14:
                    buckets["stale_gt_14d"] += 1
                    t["stale_gt_14d"] += 1
                elif age >= 0:
                    t["fresh_le_14d"] += 1
                try:
                    sat = satrec_from_record(r)
                except (ElementSetError, ValueError):
                    parse_fail += 1
                    continue
                code, _, _ = sat.sgp4(jd, fr)
                if code != 0:
                    sgp4_codes[str(code)] += 1
                    sgp4_by_format[r["element_format"]] += 1
                    sgp4_fail_ages.append(age)
                    if len(sgp4_examples) < 10:
                        sgp4_examples.append({"tle_id": r["tle_id"], "norad_id": r["norad_id"],
                                              "format": r["element_format"], "code": int(code),
                                              "age_days": round(age, 1)})
            ages.sort()

            def pct(p):
                return round(ages[min(len(ages) - 1, int(p * (len(ages) - 1)))], 3) if ages else None

            out["latest_element_sets"] = {
                "count": len(records), "by_format": dict(by_format), "age_buckets": dict(buckets),
                "age_days_p50_p75_p95_max": [pct(.5), pct(.75), pct(.95), pct(1.0)],
                "future_dated": future,
                "by_object_type": {k: dict(v) for k, v in sorted(by_type.items())},
            }
            out["sgp4"] = {"parse_failures": parse_fail, "nonzero_error_total": sum(sgp4_codes.values()),
                           "nonzero_error_codes": dict(sgp4_codes), "nonzero_by_format": dict(sgp4_by_format),
                           "failing_min_age_days": round(min(sgp4_fail_ages), 2) if sgp4_fail_ages else None,
                           "examples": sgp4_examples,
                           "ok": len(records) - parse_fail - sum(sgp4_codes.values())}

            if await conn.fetchval("SELECT to_regclass('public.ingestion_runs') IS NOT NULL"):
                runs = await conn.fetch(
                    "SELECT id, stage, feed_group, status, http_status, records_received, records_valid, "
                    "records_rejected, rows_inserted, detail->'rejected_sample' AS rejected FROM ingestion_runs ORDER BY id")
                reasons = Counter()
                for r in runs:
                    if r["stage"] == "validate" and r["rejected"]:
                        for item in json.loads(r["rejected"]):
                            reasons[item["reason"]] += 1
                out["ingestion_runs"] = [{k: v for k, v in dict(r).items() if k != "rejected"} for r in runs]
                out["omm_rejections_by_reason"] = dict(reasons)
                out["omm_rejections_detail"] = [json.loads(r["rejected"]) for r in runs
                                                if r["stage"] == "validate" and r["rejected"]]
            st = await get_ingestion_status(conn, snapshot)
            out["ingestion_status"] = {"state": st["state"], "reasons": st["reasons"]}
            return out
        finally:
            await tx.rollback()
    finally:
        await conn.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(exclude_quarantine="--no-quarantine-filter" not in sys.argv)),
                     default=_json, indent=2, sort_keys=True))
