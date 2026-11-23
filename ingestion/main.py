"""
Ephemeris Phase 1 entrypoint -- TLE ingestion.

Polls CelesTrak's free, no-auth groups on a fixed interval and writes new
Entity + TLEHistory rows. Run with:

    python -m ingestion.main
"""

import asyncio
import httpx
from typing import Any
try:
    import asyncpg
except ImportError:
    asyncpg = None

from ingestion.config import load_settings
from ingestion.celestrak_client import CelesTrakClient, CELESTRAK_GROUPS
from ingestion.normalize import insert_tle_record, batch_insert_tle_records, batch_upsert_satcat_records

# "stations" covers the ISS; "starlink" covers sampled starlink fleet;
# "last-30-days" catches new launches (ties into Phase 5's launch-to-entity promotion).
GROUPS_TO_INGEST = ["stations", "starlink", "last-30-days", "debris", "fengyun-1c-debris", "iridium-33-debris", "cosmos-2251-debris", "science", "geostationary", "active"]


async def run_ingestion_cycle(client: CelesTrakClient, http_client: httpx.AsyncClient, pool: Any):
    import time
    total_new = 0
    log_lines = []
    log_lines.append("\n=== INGESTION CYCLE PROFILE PROGRESS ===")
    for group in GROUPS_TO_INGEST:
        start_fetch = time.perf_counter()
        try:
            records = await client.fetch_group(http_client, group)
        except Exception as exc:
            log_lines.append(f"[celestrak] error fetching group '{group}': {exc}")
            continue
        fetch_time = time.perf_counter() - start_fetch

        start_write = time.perf_counter()
        async with pool.acquire() as conn:
            new_count, total_sgp4, total_db = await batch_insert_tle_records(conn, records, source="celestrak")
        write_phase_time = time.perf_counter() - start_write
        
        avg_sgp4 = (total_sgp4 / len(records)) if records else 0.0
        avg_db = (total_db / len(records)) if records else 0.0
        
        line_info = (
            f"Group '{group}':\n"
            f"  - Records parsed: {len(records)}\n"
            f"  - CelesTrak Fetch Time: {fetch_time:.3f}s\n"
            f"  - Total SGP4 Math Time: {total_sgp4:.3f}s (avg {avg_sgp4*1000:.3f}ms/obj)\n"
            f"  - Total DB Query/Write Time: {total_db:.3f}s (avg {avg_db*1000:.3f}ms/obj)\n"
            f"  - Total Write Phase Execution: {write_phase_time:.3f}s\n"
            f"  - New TLEs written: {new_count}"
        )
        print(line_info)
        log_lines.append(line_info)
        total_new += new_count

    log_lines.append("========================================\n")
    print("========================================\n")
    
    with open("ingestion_profile.txt", "w") as f:
        f.write("\n".join(log_lines))
        
    return total_new


async def main():
    settings = load_settings()
    pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    client = CelesTrakClient()

    print("Ephemeris TLE ingestion starting -- Ctrl+C to stop")
    import sys
    async with httpx.AsyncClient(timeout=30) as http_client:
        while True:
            await run_ingestion_cycle(client, http_client, pool)
            if "--run-once" in sys.argv:
                break
            await asyncio.sleep(settings.tle_poll_interval_seconds)


if __name__ == "__main__":
    asyncio.run(main())
