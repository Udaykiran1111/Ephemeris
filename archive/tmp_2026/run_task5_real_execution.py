import asyncio
import os
import sys
import asyncpg

sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))

from backend.config import load_settings
from backend.db import init_pool, close_pool, get_pool
from ingestion.satcat_bulk import refresh_satcat_database

DATABASE_URL = load_settings().database_url

async def run_task5_manual_execution():
    out_file = "d:/Downloads/ephemeris1/tmp/task5_manual_execution_results.txt"
    conn = await asyncpg.connect(DATABASE_URL)
    
    try:
        with open(out_file, "w", encoding="utf-8") as out:
            out.write("=== TASK 5: MANUAL REAL EXECUTION OF REFACTORED SATCAT REFRESH ===\n\n")

            # 1. PRE-EXECUTION AUDIT COUNTS
            out.write("--- 1. PRE-EXECUTION COUNTS ---\n")
            ent_cnt_pre = await conn.fetchval("SELECT COUNT(*) FROM entities;")
            alert_cnt_pre = await conn.fetchval("SELECT COUNT(*) FROM alerts;")
            case_cnt_pre = await conn.fetchval("SELECT COUNT(*) FROM cases;")
            out.write(f"SELECT COUNT(*) FROM entities; => {ent_cnt_pre:,}\n")
            out.write(f"SELECT COUNT(*) FROM alerts;   => {alert_cnt_pre:,}\n")
            out.write(f"SELECT COUNT(*) FROM cases;    => {case_cnt_pre:,}\n\n")

            # 2. RUN REAL REFRESH_SATCAT_DATABASE PIPELINE
            out.write("--- 2. EXECUTING SHARED REFRESH_SATCAT_DATABASE PIPELINE ---\n")
            await conn.close()
            
            await init_pool()
            pool = get_pool()
            
            res = await refresh_satcat_database(pool, sanity_floor=25000)
            out.write(f"Status: {res['status']}\n")
            out.write(f"Total Fetched & Validated: {res['total_fetched']:,}\n")
            out.write(f"Update Executed: {res['update_status']}\n")
            out.write(f"Insert Executed: {res['insert_status']}\n\n")

            # Re-open conn for post-audit
            conn = await asyncpg.connect(DATABASE_URL)

            # 3. POST-EXECUTION AUDIT COUNTS
            out.write("--- 3. POST-EXECUTION COUNTS ---\n")
            ent_cnt_post = await conn.fetchval("SELECT COUNT(*) FROM entities;")
            alert_cnt_post = await conn.fetchval("SELECT COUNT(*) FROM alerts;")
            case_cnt_post = await conn.fetchval("SELECT COUNT(*) FROM cases;")
            out.write(f"SELECT COUNT(*) FROM entities; => {ent_cnt_post:,}\n")
            out.write(f"SELECT COUNT(*) FROM alerts;   => {alert_cnt_post:,}\n")
            out.write(f"SELECT COUNT(*) FROM cases;    => {case_cnt_post:,}\n\n")

            out.write("--- 4. DELTA & VERIFICATION SUMMARY ---\n")
            ent_diff = ent_cnt_post - ent_cnt_pre
            alerts_diff = alert_cnt_post - alert_cnt_pre
            cases_diff = case_cnt_post - case_cnt_pre
            
            out.write(f"Entities Delta: {ent_diff} (expected 0 since all 70,244 are cataloged)\n")
            out.write(f"Alerts Delta:   {alerts_diff}\n")
            out.write(f"Cases Delta:    {cases_diff}\n")
            out.write(f"Side-effects verification: {'PASSED (0 side effects)' if alerts_diff == 0 and cases_diff == 0 else 'FAILED'}\n")

    finally:
        await conn.close()
        await close_pool()

if __name__ == "__main__":
    asyncio.run(run_task5_manual_execution())
