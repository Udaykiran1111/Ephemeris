"""Read-only Phase 2B snapshot of real stored TLE records.

This is an audit helper, not application runtime code. It opens one PostgreSQL
REPEATABLE READ / READ ONLY transaction, prints no DSN or TLE text, and always
rolls the transaction back.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import asyncpg
import numpy as np
from dotenv import load_dotenv
from sgp4.api import Satrec, jday

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.propagation import propagate_positions_vectorized

load_dotenv(ROOT / ".env")


def _epoch_from_satrec(sat: Satrec) -> datetime:
    year = 2000 + sat.epochyr if sat.epochyr < 57 else 1900 + sat.epochyr
    return datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=sat.epochdays - 1.0)


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"unsupported JSON value {type(value)!r}")


async def _run() -> dict[str, Any]:
    from backend.config import load_settings

    conn = await asyncpg.connect(load_settings().database_url, timeout=20)
    try:
        transaction = conn.transaction(isolation="repeatable_read", readonly=True)
        await transaction.start()
        try:
            isolation = await conn.fetchval("SHOW transaction_isolation")
            read_only = await conn.fetchval("SHOW transaction_read_only")
            snapshot = await conn.fetchval("SELECT clock_timestamp()")
            await conn.execute("SET LOCAL statement_timeout = '120s'")

            columns = await conn.fetch(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name IN ('entities', 'tle_history')"
            )
            schema = {(row["table_name"], row["column_name"]) for row in columns}
            public_tables = [
                row["table_name"]
                for row in await conn.fetch(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name"
                )
            ]
            legacy_plan_tables = [table for table in ("launch_plans", "launch_conjunctions") if table in public_tables]
            legacy_plan_columns: dict[str, list[str]] = {}
            legacy_plan_counts: dict[str, int] = {}
            for table in legacy_plan_tables:
                legacy_plan_columns[table] = [
                    row["column_name"]
                    for row in await conn.fetch(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND table_name = $1 ORDER BY ordinal_position",
                        table,
                    )
                ]
                legacy_plan_counts[table] = await conn.fetchval(f'SELECT count(*) FROM "{table}"')
            required = {("entities", "id"), ("entities", "norad_id"), ("entities", "object_type"),
                        ("tle_history", "id"), ("tle_history", "entity_id"), ("tle_history", "epoch"),
                        ("tle_history", "line1"), ("tle_history", "line2")}
            if not required.issubset(schema):
                raise RuntimeError("required entities/tle_history columns are not present")

            counts = await conn.fetchrow(
                """
                WITH latest AS (
                  SELECT DISTINCT ON (entity_id) entity_id, epoch
                  FROM tle_history ORDER BY entity_id, epoch DESC
                )
                SELECT
                  (SELECT count(*) FROM entities) AS entities,
                  (SELECT count(*) FROM tle_history) AS tle_rows,
                  count(*) AS latest_tles,
                  count(*) FILTER (WHERE $1 - epoch <= interval '1 day') AS fresh_1d,
                  count(*) FILTER (WHERE $1 - epoch <= interval '3 days') AS fresh_3d,
                  count(*) FILTER (WHERE $1 - epoch <= interval '7 days') AS fresh_7d,
                  count(*) FILTER (WHERE $1 - epoch <= interval '14 days') AS fresh_14d,
                  count(*) FILTER (WHERE $1 - epoch > interval '14 days') AS stale_over_14d,
                  count(*) FILTER (WHERE epoch > $1) AS future_epoch,
                  min(epoch) AS oldest_latest_epoch,
                  max(epoch) AS newest_latest_epoch,
                  percentile_cont(ARRAY[0.5, 0.9, 0.99, 1.0]) WITHIN GROUP
                    (ORDER BY extract(epoch FROM ($1 - epoch)) / 86400.0) AS age_days_percentiles
                FROM latest
                """,
                snapshot,
            )

            type_rows = await conn.fetch(
                """
                WITH latest AS (
                  SELECT DISTINCT ON (entity_id) entity_id, epoch
                  FROM tle_history ORDER BY entity_id, epoch DESC
                )
                SELECT e.object_type, count(*) AS latest_tles,
                       count(*) FILTER (WHERE $1 - l.epoch <= interval '14 days') AS fresh_14d,
                       count(*) FILTER (WHERE $1 - l.epoch > interval '14 days') AS stale_over_14d
                FROM latest l JOIN entities e ON e.id = l.entity_id
                GROUP BY e.object_type ORDER BY latest_tles DESC, e.object_type
                """,
                snapshot,
            )

            records = [dict(row) for row in await conn.fetch(
                """
                SELECT DISTINCT ON (e.id)
                  th.id AS tle_id, e.id AS entity_id, e.norad_id, e.name, e.object_type,
                  th.epoch, th.perigee_km, th.apogee_km, th.source, th.line1, th.line2
                FROM entities e JOIN tle_history th ON th.entity_id = e.id
                WHERE th.line1 IS NOT NULL AND th.line2 IS NOT NULL
                ORDER BY e.id, th.epoch DESC
                """
            )]

            # Propagate every current stored TLE at one transaction snapshot.
            jd, fr = jday(snapshot.year, snapshot.month, snapshot.day,
                          snapshot.hour, snapshot.minute, snapshot.second + snapshot.microsecond / 1_000_000.0)
            usable_records: list[dict[str, Any]] = []
            parse_failures: list[dict[str, Any]] = []
            parse_failure_count = 0
            sgp4_error_counts: dict[str, int] = {}
            sgp4_error_examples: list[dict[str, Any]] = []
            for record in records:
                try:
                    sat = Satrec.twoline2rv(record["line1"], record["line2"])
                except Exception as exc:  # noqa: BLE001
                    parse_failure_count += 1
                    if len(parse_failures) < 20:
                        parse_failures.append({"tle_id": record["tle_id"], "norad_id": record["norad_id"], "error": type(exc).__name__})
                    continue
                code, _, _ = sat.sgp4(jd, fr)
                if code != 0:
                    sgp4_error_counts[str(code)] = sgp4_error_counts.get(str(code), 0) + 1
                    if len(sgp4_error_examples) < 20:
                        sgp4_error_examples.append({"tle_id": record["tle_id"], "norad_id": record["norad_id"], "error_code": int(code)})
                    continue
                usable_records.append(record)

            # Independent wrapper/direct comparison for real records across
            # documented altitude regimes. No TLE text leaves this process.
            def regime(record: dict[str, Any]) -> str | None:
                perigee, apogee = record.get("perigee_km"), record.get("apogee_km")
                if perigee is None or apogee is None:
                    return None
                if apogee < 2000.0:
                    return "LEO"
                if perigee >= 2000.0 and apogee < 30000.0:
                    return "MEO"
                if perigee >= 30000.0 and apogee >= 30000.0:
                    return "GEO"
                return "OTHER"

            selected: list[dict[str, Any]] = []
            for wanted in ("LEO", "MEO", "GEO"):
                candidates = [record for record in usable_records if regime(record) == wanted]
                candidates.sort(key=lambda record: (record["epoch"], record["norad_id"]), reverse=True)
                selected.extend(candidates[:3])

            representative: list[dict[str, Any]] = []
            for record in selected:
                sat = Satrec.twoline2rv(record["line1"], record["line2"])
                code, direct_position, direct_velocity = sat.sgp4(jd, fr)
                wrapped = propagate_positions_vectorized([record], at_time=snapshot)
                if code != 0 or not wrapped:
                    representative.append({
                        "tle_id": record["tle_id"], "norad_id": record["norad_id"], "name": record["name"],
                        "object_type": record["object_type"], "regime": regime(record), "epoch": record["epoch"],
                        "age_days": (snapshot - record["epoch"]).total_seconds() / 86400.0,
                        "wrapper_comparison": "unavailable",
                    })
                    continue
                item = wrapped[0]
                wrapped_position = np.array([item["eci_x_km"], item["eci_y_km"], item["eci_z_km"]])
                wrapped_velocity = np.array([item["eci_vx_kms"], item["eci_vy_kms"], item["eci_vz_kms"]])
                representative.append({
                    "tle_id": record["tle_id"], "norad_id": record["norad_id"], "name": record["name"],
                    "object_type": record["object_type"], "regime": regime(record), "epoch": record["epoch"],
                    "age_days": (snapshot - record["epoch"]).total_seconds() / 86400.0,
                    "direct_sgp4_error_code": int(code),
                    "position_max_abs_residual_km": float(np.max(np.abs(wrapped_position - np.array(direct_position)))),
                    "velocity_max_abs_residual_km_s": float(np.max(np.abs(wrapped_velocity - np.array(direct_velocity)))),
                    "tle_epoch_from_text": _epoch_from_satrec(sat),
                })

            # No raw TLE lines or connection values are included in stdout.
            return {
                "snapshot_utc": snapshot,
                "isolation": isolation,
                "read_only": read_only,
                "public_tables": public_tables,
                "legacy_plan_columns": legacy_plan_columns,
                "legacy_plan_counts": legacy_plan_counts,
                "counts": dict(counts),
                "object_types": [dict(row) for row in type_rows],
                "latest_tle_records": len(records),
                "usable_sgp4_records": len(usable_records),
                "parse_failure_count": parse_failure_count,
                "parse_failure_examples": parse_failures,
                "sgp4_error_counts": sgp4_error_counts,
                "sgp4_error_examples": sgp4_error_examples,
                "representative_records": representative,
                "representative_regimes_found": sorted({row["regime"] for row in representative}),
            }
        finally:
            await transaction.rollback()
    finally:
        await conn.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(_run()), default=_json_value, indent=2, sort_keys=True))
