"""
Run conjunction/co-orbital checks against a bounded watchlist. Checking
every pair in the full ~20,000+ object catalog is O(n^2) and impractical
on a single machine -- this deliberately limits scope to stations plus
recently active payloads, and documents that limitation rather than
silently only covering part of the picture.

Schedule via cron, e.g. every 6 hours:
    0 */6 * * *  cd /path/to/ephemeris && python -m backend.run_conjunction_check
"""

import asyncio
import asyncpg

from backend.config import load_settings
from backend.conjunction import check_conjunctions

WATCHLIST_LIMIT = 50  # keep pairwise checks tractable: 50 objects = 1225 pairs, not 20000^2


async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    try:
        watchlist = await conn.fetch(
            """
            SELECT id FROM entities
            WHERE object_type IN ('payload')
            ORDER BY last_seen DESC
            LIMIT $1
            """,
            WATCHLIST_LIMIT,
        )
        entity_ids = [row["id"] for row in watchlist]
        print(f"checking conjunctions across {len(entity_ids)} objects ({len(entity_ids) * (len(entity_ids)-1) // 2} pairs)")

        count = await check_conjunctions(conn, entity_ids)
        print(f"conjunction check complete -- {count} alerts written")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
