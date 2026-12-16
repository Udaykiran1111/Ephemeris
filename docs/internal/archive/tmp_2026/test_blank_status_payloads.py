import asyncio
import os
import sys
import json
import asyncpg

sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))

from backend.config import load_settings

DATABASE_URL = load_settings().database_url

async def run_payload_blank_status_investigation():
    out_file = "d:/Downloads/ephemeris1/tmp/blank_status_payload_results.txt"
    conn = await asyncpg.connect(DATABASE_URL)
    
    try:
        q_sql = """
        SELECT norad_id, name, ops_status_code, launch_date, decay_date
        FROM satcat_staging
        WHERE object_type = 'payload'
          AND (ops_status_code = '' OR ops_status_code IS NULL)
          AND launch_date >= CURRENT_DATE - INTERVAL '90 days'
        ORDER BY launch_date DESC
        LIMIT 10;
        """
        
        q_count = """
        SELECT COUNT(*)
        FROM satcat_staging
        WHERE object_type = 'payload'
          AND (ops_status_code = '' OR ops_status_code IS NULL)
          AND launch_date >= CURRENT_DATE - INTERVAL '90 days';
        """
        
        q_total_payload_90d = """
        SELECT COUNT(*)
        FROM satcat_staging
        WHERE object_type = 'payload'
          AND launch_date >= CURRENT_DATE - INTERVAL '90 days';
        """

        rows = await conn.fetch(q_sql)
        count_blank_payloads = await conn.fetchval(q_count)
        count_total_payloads = await conn.fetchval(q_total_payload_90d)

        with open(out_file, "w", encoding="utf-8") as out:
            out.write("=== CORRECTED BLANK-STATUS PAYLOAD INVESTIGATION (LAST 90 DAYS) ===\n\n")
            out.write(f"SQL Query Executed:\n{q_sql.strip()}\n\n")
            out.write(f"Total payloads launched in last 90 days: {count_total_payloads:,}\n")
            out.write(f"Blank-status payloads launched in last 90 days: {count_blank_payloads:,}\n\n")
            out.write("Raw Output Rows:\n")
            out.write(" norad_id | name | ops_status_code | launch_date | decay_date \n")
            out.write("----------+------+-----------------+-------------+------------\n")
            for r in rows:
                ldate = str(r["launch_date"]) if r["launch_date"] else "NULL"
                ddate = str(r["decay_date"]) if r["decay_date"] else "NULL"
                code = r["ops_status_code"] if r["ops_status_code"] != "" else "<empty>"
                out.write(f" {r['norad_id']:<8} | {r['name']:<25} | {code:<15} | {ldate:<11} | {ddate:<10}\n")
            out.write(f"({len(rows)} rows returned)\n")

    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(run_payload_blank_status_investigation())
