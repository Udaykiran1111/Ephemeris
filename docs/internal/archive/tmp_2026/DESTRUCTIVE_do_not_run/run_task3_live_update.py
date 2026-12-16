import asyncio
import os
import sys
import json
from datetime import datetime
import asyncpg

sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))

from backend.config import load_settings

DATABASE_URL = load_settings().database_url

async def run_live_update_and_investigation():
    out_file = "d:/Downloads/ephemeris1/tmp/task3_live_update_results.txt"
    conn = await asyncpg.connect(DATABASE_URL)
    
    try:
        with open(out_file, "w", encoding="utf-8") as out:
            out.write("=== TASK 3 LIVE UPDATE & BLANK STATUS INVESTIGATION RESULTS ===\n\n")

            # --- PRE-TRANSACTION AUDIT COUNTS ---
            out.write("--- PRE-TRANSACTION ALERTS AND CASES COUNTS ---\n")
            alert_cnt_pre = await conn.fetchval("SELECT COUNT(*) FROM alerts;")
            case_cnt_pre = await conn.fetchval("SELECT COUNT(*) FROM cases;")
            out.write(f"SELECT COUNT(*) FROM alerts; => {alert_cnt_pre}\n")
            out.write(f"SELECT COUNT(*) FROM cases;  => {case_cnt_pre}\n\n")

            # --- TRANSACTIONAL LIVE UPDATE ON ENTITIES ---
            out.write("--- EXECUTING TRANSACTIONAL LIVE UPDATE ON ENTITIES TABLE ---\n")
            q_update = """
            BEGIN;

            UPDATE entities e
            SET object_type_prev = e.object_type,
                object_type = s.object_type,
                satcat_object_type = s.raw_object_type,
                ops_status_code = s.ops_status_code,
                decay_date = s.decay_date,
                country = COALESCE(NULLIF(s.owner, ''), e.country),
                launch_date = COALESCE(s.launch_date, e.launch_date),
                satcat_updated_at = NOW(),
                last_seen = NOW()
            FROM satcat_staging s
            WHERE e.norad_id = s.norad_id;

            COMMIT;
            """
            
            async with conn.transaction():
                res = await conn.execute("""
                    UPDATE entities e
                    SET object_type_prev = e.object_type,
                        object_type = s.object_type,
                        satcat_object_type = s.raw_object_type,
                        ops_status_code = s.ops_status_code,
                        decay_date = s.decay_date,
                        country = COALESCE(NULLIF(s.owner, ''), e.country),
                        launch_date = COALESCE(s.launch_date, e.launch_date),
                        satcat_updated_at = NOW(),
                        last_seen = NOW()
                    FROM satcat_staging s
                    WHERE e.norad_id = s.norad_id;
                """)
                out.write(f"Entities update execution status: {res}\n\n")

            # --- POST-TRANSACTION AUDIT COUNTS ---
            out.write("--- POST-TRANSACTION ALERTS AND CASES COUNTS ---\n")
            alert_cnt_post = await conn.fetchval("SELECT COUNT(*) FROM alerts;")
            case_cnt_post = await conn.fetchval("SELECT COUNT(*) FROM cases;")
            out.write(f"SELECT COUNT(*) FROM alerts; => {alert_cnt_post}\n")
            out.write(f"SELECT COUNT(*) FROM cases;  => {case_cnt_post}\n\n")

            # Verify side-effects
            alerts_diff = alert_cnt_post - alert_cnt_pre
            cases_diff = case_cnt_post - case_cnt_pre
            out.write(f"Alerts Delta: {alerts_diff} | Cases Delta: {cases_diff}\n")
            out.write(f"Side-effects verification: {'PASSED (0 side effects)' if alerts_diff == 0 and cases_diff == 0 else 'FAILED'}\n\n\n")

            # --- VERIFY UPDATED ENTITIES OBJECT TYPE DISTRIBUTION ---
            out.write("--- POST-UPDATE ENTITIES TABLE OBJECT_TYPE BREAKDOWN ---\n")
            q_entities_breakdown = """
            SELECT object_type, COUNT(*) 
            FROM entities 
            GROUP BY object_type 
            ORDER BY COUNT(*) DESC;
            """
            rows_ent = await conn.fetch(q_entities_breakdown)
            out.write(" object_type | count \n")
            out.write("-------------+-------\n")
            for r in rows_ent:
                out.write(f" {r['object_type']:<11} | {r['count']:>5}\n")
            out.write(f"({len(rows_ent)} rows)\n\n\n")

            # --- INVESTIGATION: BLANK-STATUS OBJECTS LAUNCHED IN LAST 90 DAYS ---
            out.write("--- INVESTIGATION: 5 SAMPLE BLANK-STATUS OBJECTS LAUNCHED IN LAST 90 DAYS ---\n")
            q_blank_recent = """
            SELECT norad_id, name, raw_object_type, object_type, ops_status_code, owner, launch_date, decay_date, intl_designator
            FROM satcat_staging
            WHERE (ops_status_code = '' OR ops_status_code IS NULL)
              AND launch_date >= CURRENT_DATE - INTERVAL '90 days'
            ORDER BY launch_date DESC
            LIMIT 5;
            """
            out.write(f"SQL:\n{q_blank_recent.strip()}\n\nRaw Records:\n")
            rows_blank = await conn.fetch(q_blank_recent)
            for r in rows_blank:
                rec = dict(r)
                if rec.get("launch_date"):
                    rec["launch_date"] = str(rec["launch_date"])
                if rec.get("decay_date"):
                    rec["decay_date"] = str(rec["decay_date"])
                out.write(json.dumps(rec, indent=2) + "\n")
            out.write(f"\nTotal blank-status objects launched in last 90 days: ")
            
            cnt_blank_90d = await conn.fetchval("""
                SELECT COUNT(*) FROM satcat_staging
                WHERE (ops_status_code = '' OR ops_status_code IS NULL)
                  AND launch_date >= CURRENT_DATE - INTERVAL '90 days';
            """)
            cnt_active_90d = await conn.fetchval("""
                SELECT COUNT(*) FROM satcat_staging
                WHERE ops_status_code = '+'
                  AND launch_date >= CURRENT_DATE - INTERVAL '90 days';
            """)
            out.write(f"{cnt_blank_90d:,} (vs {cnt_active_90d:,} with explicit '+' status)\n")

    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(run_live_update_and_investigation())
