import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db import init_pool, close_pool, get_pool

async def cleanup():
    await init_pool()
    pool = get_pool()
    async with pool.acquire() as conn:
        deleted = await conn.execute(
            "DELETE FROM alerts WHERE id IN (396851, 396852, 396853, 396854)"
        )
        print(f"[CLEANUP] Deleted rows result: {deleted}")
        
        # Verify remaining alerts
        rows = await conn.fetch(
            """
            SELECT id, entity_id, related_entity_id, rule, trigger_value, detail, created_at
            FROM alerts
            WHERE rule IN ('conjunction_risk', 'co_orbital_proximity')
            ORDER BY created_at DESC
            LIMIT 5
            """
        )
        print("\n[CLEANUP VERIFICATION] Top 5 alerts after synthetic row deletion:")
        for r in rows:
            print(f"  ID #{r['id']} | Rule: {r['rule']} | Detail: {r['detail']}")
    await close_pool()

if __name__ == "__main__":
    asyncio.run(cleanup())
