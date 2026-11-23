"""
Run anomaly checks once and exit. Schedule this externally, e.g.:

    */30 * * * *  cd /path/to/ephemeris && python -m backend.run_anomaly_check

(30 min is reasonable given CelesTrak itself typically updates hourly.)
"""

import asyncio
import asyncpg

from backend.config import load_settings
from backend.anomaly import check_orbit_decay_and_maneuvers, check_catalog_gaps


async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    try:
        decay_maneuver_count = await check_orbit_decay_and_maneuvers(conn)
        gap_count = await check_catalog_gaps(conn)
        print(
            f"anomaly check complete -- {decay_maneuver_count} decay/maneuver alerts, "
            f"{gap_count} catalog-gap alerts written"
        )
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
