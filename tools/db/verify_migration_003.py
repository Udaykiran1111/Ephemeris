"""Integration check for migration 003 against a SCRATCH database only.

    venv\\Scripts\\python.exe tools\\db\\verify_migration_003.py --dsn postgresql://.../ephemeris_scratch_003

Refuses to run against a database named 'ephemeris'. Uses fake HTTP (fixture
OMM records exported from a known TLE); never contacts CelesTrak.
Writes OMM rows and ingestion_runs rows into the scratch DB.
"""
import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import asyncpg  # noqa: E402
from sgp4 import exporter  # noqa: E402
from sgp4.api import Satrec  # noqa: E402

from backend.plan.conjunction import fetch_catalog_tles, prefilter_catalog_by_altitude, get_sat_epoch_dt_from_rec  # noqa: E402
from backend.propagation import propagate_positions_vectorized, propagate_record  # noqa: E402
from pipeline.run import run_group  # noqa: E402
from pipeline.status import get_ingestion_status  # noqa: E402
from tests.fakes import FakeHttp  # noqa: E402

L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"
TEST_NORAD = 299901  # synthetic; within sgp4 Alpha-5 limit (<= 339999)


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


async def main(dsn: str) -> None:
    db = urlparse(dsn).path.lstrip("/")
    if db == "ephemeris" or not db.startswith("ephemeris_scratch"):
        raise SystemExit(f"refusing: '{db}' is not a scratch database")
    conn = await asyncpg.connect(dsn)
    try:
        before = await conn.fetchval("SELECT count(*) FROM tle_history")
        st = await get_ingestion_status(conn)
        check(st["state"] == "STALE", f"status STALE before any recorded success ({st['reasons'][0]})")

        rec = exporter.export_omm(Satrec.twoline2rv(L1, L2), "EPHEMERIS MIGRATION TEST")
        rec.update(NORAD_CAT_ID=TEST_NORAD, OBJECT_ID="2026-999Z")
        http = FakeHttp(200, json.dumps([rec]))
        out = await run_group(conn, http, "stations", now=datetime(2019, 12, 10, tzinfo=timezone.utc),
                              respect_interval=False)
        check(out.rows_inserted == 1, f"pipeline wrote 1 OMM row via fake HTTP (outcome={out.fetch_status})")
        stages = await conn.fetch("SELECT stage, status FROM ingestion_runs ORDER BY id")
        check([(r["stage"], r["status"]) for r in stages][-3:] ==
              [("fetch", "success"), ("validate", "success"), ("normalize", "success")],
              "ingestion_runs recorded fetch/validate/normalize")

        row = await conn.fetchrow(
            """SELECT t.* FROM tle_history t JOIN entities e ON e.id = t.entity_id
               WHERE e.norad_id = $1""", TEST_NORAD)
        check(row["line1"] is None and row["element_format"] == "OMM", "OMM row stored with NULL lines")
        check(propagate_record(dict(row), datetime(2019, 12, 9, 21, tzinfo=timezone.utc)) is not None,
              "propagate_record works on the stored OMM row (jsonb round-trip)")
        check(get_sat_epoch_dt_from_rec(dict(row)) is not None, "epoch extraction works on OMM row")

        catalog = await fetch_catalog_tles(conn)
        ours = [c for c in catalog if c["norad_id"] == TEST_NORAD]
        check(len(ours) == 1, f"Plan catalogue query includes OMM rows ({len(catalog)} latest element sets)")
        legacy = [c for c in catalog if c["norad_id"] == 25544]
        check(bool(legacy) and legacy[0]["element_format"] == "TLE", "legacy TLE rows still served")
        check(len(prefilter_catalog_by_altitude(ours, 1000.0)) == 1, "altitude prefilter handles OMM")
        pos = propagate_positions_vectorized(ours, datetime(2019, 12, 9, 21, tzinfo=timezone.utc))
        check(len(pos) == 1, "vectorized propagation handles OMM")

        try:
            await conn.execute(
                "INSERT INTO tle_history (entity_id, epoch, element_format, source, raw_payload) "
                "VALUES ($1, now(), 'OMM', 'celestrak', '{}'::jsonb)", row["entity_id"])
            check(False, "constraint should reject OMM row without omm")
        except asyncpg.CheckViolationError:
            check(True, "elements_present constraint rejects OMM row without omm JSON")
        try:
            await conn.execute(
                "INSERT INTO tle_history (entity_id, epoch, source, raw_payload) "
                "VALUES ($1, now(), 'celestrak', '{}'::jsonb)", row["entity_id"])
            check(False, "constraint should reject TLE row without lines")
        except asyncpg.CheckViolationError:
            check(True, "elements_present constraint rejects TLE row without lines")

        st = await get_ingestion_status(conn)
        check(st["state"] == "STALE", "status stays STALE: fixture epoch (2019) is not fresh element data")

        down = (ROOT / "db/migrations/003_omm_elements_and_ingestion_runs.down.sql").read_text()
        try:
            await conn.execute(down)
            check(False, "rollback should refuse once OMM rows exist")
        except asyncpg.RaiseError:
            await conn.execute("ROLLBACK")  # the down script opened a transaction before raising
            check(True, "rollback refuses once OMM rows exist")
        check(await conn.fetchval("SELECT count(*) FROM tle_history WHERE element_format='OMM'") == 1,
              "refused rollback left OMM row and columns intact")

        after = await conn.fetchval("SELECT count(*) FROM tle_history")
        check(after == before + 1, f"tle_history grew by exactly 1 ({before} -> {after})")
    finally:
        await conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    asyncio.run(main(ap.parse_args().dsn))
