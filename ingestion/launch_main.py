"""
Ephemeris launch ingestion -- polls Launch Library 2 and auto-promotes
successful launches to tracked entities once they appear in the TLE
catalog. Run standalone or via cron:

    python -m ingestion.launch_main
"""

import asyncio
import httpx
import asyncpg

from ingestion.config import load_settings
from ingestion.launch_library_client import LaunchLibraryClient
from ingestion.normalize import insert_or_update_launch, promote_launches_to_entities

LAUNCH_POLL_INTERVAL_SECONDS = 1800  # 30 min -- launch schedules don't change that fast


async def run_cycle(client: LaunchLibraryClient, http_client: httpx.AsyncClient, pool: asyncpg.Pool):
    try:
        launches = await client.fetch_upcoming(http_client, limit=30)
    except Exception as exc:
        print(f"[launch_library] error: {exc}")
        return

    async with pool.acquire() as conn:
        for record in launches:
            await insert_or_update_launch(conn, record)
        promoted = await promote_launches_to_entities(conn)

    print(f"[launch_library] {len(launches)} launches synced, {promoted} newly promoted to entities")


async def main():
    settings = load_settings()
    pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    client = LaunchLibraryClient()

    print("Ephemeris launch ingestion starting -- Ctrl+C to stop")
    async with httpx.AsyncClient(timeout=30) as http_client:
        while True:
            await run_cycle(client, http_client, pool)
            await asyncio.sleep(LAUNCH_POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
