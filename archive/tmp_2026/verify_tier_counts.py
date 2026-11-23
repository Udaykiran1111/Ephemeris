import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))
from backend.db import init_pool, close_pool

async def run_tier_queries():
    pool = await init_pool()
    async with pool.acquire() as conn:
        print("=== TASK 7: CATALOG TIER BREAKDOWN VERIFICATION ===")
        
        # Query requested by user:
        cnt_staging_not_decayed = await conn.fetchval("SELECT COUNT(*) FROM satcat_staging WHERE ops_status_code != 'D';")
        cnt_staging_decayed = await conn.fetchval("SELECT COUNT(*) FROM satcat_staging WHERE ops_status_code = 'D';")
        cnt_staging_total = await conn.fetchval("SELECT COUNT(*) FROM satcat_staging;")
        
        print(f"satcat_staging non-decayed (ops_status_code != 'D'): {cnt_staging_not_decayed:,}")
        print(f"satcat_staging decayed (ops_status_code = 'D'):     {cnt_staging_decayed:,}")
        print(f"satcat_staging total:                               {cnt_staging_total:,}\n")
        
        # Check entities table:
        cnt_ent_not_decayed = await conn.fetchval("SELECT COUNT(*) FROM entities WHERE decay_date IS NULL;")
        cnt_ent_decayed = await conn.fetchval("SELECT COUNT(*) FROM entities WHERE decay_date IS NOT NULL;")
        cnt_ent_total = await conn.fetchval("SELECT COUNT(*) FROM entities;")
        
        print(f"entities non-decayed (decay_date IS NULL):             {cnt_ent_not_decayed:,}")
        print(f"entities decayed (decay_date IS NOT NULL):             {cnt_ent_decayed:,}")
        print(f"entities total:                                        {cnt_ent_total:,}\n")
        
        # Tier 1: Active payloads (object_type='payload' AND ops_status_code IN ('+','P','B','X') AND decay_date IS NULL)
        tier1_cnt = await conn.fetchval(
            """
            SELECT COUNT(*) FROM entities
            WHERE object_type = 'payload'
              AND ops_status_code IN ('+', 'P', 'B', 'X')
              AND decay_date IS NULL
            """
        )
        
        # Tier 2: Total non-decayed objects currently in orbit (decay_date IS NULL)
        tier2_cnt = await conn.fetchval("SELECT COUNT(*) FROM entities WHERE decay_date IS NULL;")
        
        # Tier 3: Full historical SATCAT catalog
        tier3_cnt = await conn.fetchval("SELECT COUNT(*) FROM entities;")
        
        print(f"Tier 1 (Active Operational Payloads):                {tier1_cnt:,}")
        print(f"Tier 2 (Total Non-Decayed Objects Currently in Orbit): {tier2_cnt:,}")
        print(f"Tier 3 (Full Historical SATCAT Catalog):               {tier3_cnt:,}")

    await close_pool()

if __name__ == "__main__":
    asyncio.run(run_tier_queries())
