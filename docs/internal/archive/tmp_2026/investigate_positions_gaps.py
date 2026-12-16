import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))

from backend.db import init_pool, close_pool
from backend.propagation import propagate_position, eci_to_geodetic
from datetime import datetime, timezone

async def run_investigation():
    out_file = "d:/Downloads/ephemeris1/tmp/positions_gap_investigation.txt"
    pool = await init_pool()
    
    async with pool.acquire() as conn:
        with open(out_file, "w", encoding="utf-8") as out:
            out.write("=== POSITIONS/BULK GAP INVESTIGATION ===\n\n")

            # -------------------------------------------------------------
            # QUERY 1: Active payloads without TLE history in tle_history
            # -------------------------------------------------------------
            out.write("--- 1. ACTIVE PAYLOADS TLE COVERAGE CHECK ---\n")
            total_active = await conn.fetchval(
                """
                SELECT COUNT(*) FROM entities
                WHERE object_type = 'payload'
                  AND ops_status_code IN ('+', 'P', 'B', 'X')
                  AND decay_date IS NULL
                """
            )
            
            active_with_tle = await conn.fetchval(
                """
                SELECT COUNT(DISTINCT e.id) FROM entities e
                JOIN tle_history t ON t.entity_id = e.id
                WHERE e.object_type = 'payload'
                  AND e.ops_status_code IN ('+', 'P', 'B', 'X')
                  AND e.decay_date IS NULL
                """
            )
            
            active_without_tle = await conn.fetchval(
                """
                SELECT COUNT(*) FROM entities e
                WHERE e.object_type = 'payload'
                  AND e.ops_status_code IN ('+', 'P', 'B', 'X')
                  AND e.decay_date IS NULL
                  AND NOT EXISTS (SELECT 1 FROM tle_history t WHERE t.entity_id = e.id)
                """
            )
            
            out.write(f"Total Active Payloads in entities:             {total_active:,}\n")
            out.write(f"Active Payloads WITH TLE coverage (distinct):  {active_with_tle:,}\n")
            out.write(f"Active Payloads WITHOUT TLE coverage:          {active_without_tle:,}\n\n")

            # Sample 5 active payloads without TLE
            no_tle_samples = await conn.fetch(
                """
                SELECT id, norad_id, name, country, launch_date, ops_status_code
                FROM entities e
                WHERE e.object_type = 'payload'
                  AND e.ops_status_code IN ('+', 'P', 'B', 'X')
                  AND e.decay_date IS NULL
                  AND NOT EXISTS (SELECT 1 FROM tle_history t WHERE t.entity_id = e.id)
                LIMIT 5
                """
            )
            out.write("Sample 5 Active Payloads without TLE coverage:\n")
            for r in no_tle_samples:
                out.write(f"  NORAD {r['norad_id']}: {r['name']} ({r['country']}), Launch: {r['launch_date']}, Status: {r['ops_status_code']}\n")
            out.write("\n")

            # -------------------------------------------------------------
            # QUERY 2: Total TLE Covered Entities & SGP4 Propagation Failures
            # -------------------------------------------------------------
            out.write("--- 2. ALL TLE-COVERED ENTITIES & SGP4 PROPAGATION FAILURE CHECK ---\n")
            total_tle_entities = await conn.fetchval("SELECT COUNT(DISTINCT entity_id) FROM tle_history;")
            out.write(f"Total Distinct Entities in tle_history:         {total_tle_entities:,}\n")
            
            # Fetch latest TLE for all entities with TLE history
            rows = await conn.fetch(
                """
                SELECT DISTINCT ON (e.id)
                    e.id AS entity_id, e.norad_id, e.name, e.object_type,
                    t.line1, t.line2
                FROM entities e
                JOIN tle_history t ON t.entity_id = e.id
                ORDER BY e.id, t.epoch DESC
                """
            )
            out.write(f"Fetched latest TLE rows from DB:               {len(rows):,}\n\n")
            
            now_dt = datetime.now(timezone.utc)
            failed_objects = []
            
            for row in rows:
                prop = propagate_position(row["line1"], row["line2"], now_dt)
                if prop is None:
                    failed_objects.append(row)
            
            out.write(f"SGP4 Propagation Valid Objects Count:          {len(rows) - len(failed_objects):,}\n")
            out.write(f"SGP4 Propagation Failed Objects Count:         {len(failed_objects):,}\n\n")
            
            out.write("Details of all SGP4 Failed Objects:\n")
            for f in failed_objects:
                out.write(f"  NORAD {f['norad_id']} ({f['name']}, Type: {f['object_type']}):\n")
                out.write(f"    Line1: {f['line1']}\n")
                out.write(f"    Line2: {f['line2']}\n")

            # Check if any of the failed objects are active payloads
            active_failed = [f for f in failed_objects if f['object_type'] == 'payload']
            out.write(f"\nActive Payloads among SGP4 Failures:            {len(active_failed)}\n")
            for f in active_failed:
                out.write(f"  NORAD {f['norad_id']}: {f['name']}\n")

    await close_pool()

if __name__ == "__main__":
    asyncio.run(run_investigation())
