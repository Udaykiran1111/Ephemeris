import asyncio
import os
import sys
import time
from datetime import datetime
import asyncpg

# Add workspace root to sys.path
sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))

from backend.config import load_settings
from ingestion.satcat_bulk import fetch_and_parse_satcat

DATABASE_URL = load_settings().database_url
SANITY_GATE_FLOOR = 25000

async def run_task3():
    print("=== TASK 3: SCHEMA MIGRATION & STAGING POPULATION ===", flush=True)
    out_file = "d:/Downloads/ephemeris1/tmp/task3_comparison_results.txt"
    
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        # Step 1: Run SQL Migration
        migration_sql_path = "d:/Downloads/ephemeris1/db/migrations/002_add_satcat_columns.sql"
        print(f"Applying schema migration from {migration_sql_path}...", flush=True)
        with open(migration_sql_path, "r", encoding="utf-8") as f:
            migration_sql = f.read()
        await conn.execute(migration_sql)
        print("Schema migration applied successfully.", flush=True)

        # Step 2: Fetch SATCAT Bulk Records & Run Pre-write Sanity Gate
        print("Fetching SATCAT bulk catalog for staging...", flush=True)
        records, stats = fetch_and_parse_satcat()
        total_fetched = len(records)
        print(f"Total records fetched: {total_fetched:,}", flush=True)

        if total_fetched < SANITY_GATE_FLOOR:
            raise RuntimeError(f"SANITY GATE ABORT: Fetched count {total_fetched:,} is below required floor of {SANITY_GATE_FLOOR:,}!")

        print(f"SANITY GATE PASSED: {total_fetched:,} >= {SANITY_GATE_FLOOR:,}", flush=True)

        # Step 3: Populate satcat_staging
        print("Truncating satcat_staging...", flush=True)
        await conn.execute("TRUNCATE TABLE satcat_staging;")

        print(f"Bulk inserting {total_fetched:,} records into satcat_staging...", flush=True)
        t0 = time.time()
        
        # Prepare records for executemany
        staging_data = []
        for r in records:
            ldate = datetime.strptime(r["launch_date"], "%Y-%m-%d").date() if r.get("launch_date") else None
            ddate = datetime.strptime(r["decay_date"], "%Y-%m-%d").date() if r.get("decay_date") else None
            staging_data.append((
                r["norad_id"],
                r["name"],
                r["raw_object_type"],
                r["object_type"],
                r["ops_status_code"],
                r["owner"],
                ldate,
                ddate,
                r["launch_site"],
                r["object_id"],
                r["source_feed"]
            ))

        await conn.executemany(
            """
            INSERT INTO satcat_staging (
                norad_id, name, raw_object_type, object_type, ops_status_code,
                owner, launch_date, decay_date, launch_site, intl_designator, source_feed
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            ON CONFLICT (norad_id) DO UPDATE SET
                name = EXCLUDED.name,
                raw_object_type = EXCLUDED.raw_object_type,
                object_type = EXCLUDED.object_type,
                ops_status_code = EXCLUDED.ops_status_code,
                owner = EXCLUDED.owner,
                launch_date = EXCLUDED.launch_date,
                decay_date = EXCLUDED.decay_date,
                launch_site = EXCLUDED.launch_site,
                intl_designator = EXCLUDED.intl_designator,
                fetched_at = NOW();
            """,
            staging_data
        )
        dt = time.time() - t0
        print(f"Successfully populated satcat_staging in {dt:.2f}s", flush=True)

        # Step 4: Run Section 5.4 Comparison Queries
        with open(out_file, "w", encoding="utf-8") as out:
            out.write("=== TASK 3 SECTION 5.4 COMPARISON QUERIES RAW OUTPUT ===\n\n")

            # QUERY 1: Object type diff between existing entities and satcat_staging for overlapping norad_ids
            out.write("--- QUERY 1: OBJECT_TYPE DIFF (entities vs satcat_staging) ---\n")
            q1_sql = """
            SELECT e.object_type AS entity_type, s.object_type AS satcat_type, COUNT(*)
            FROM entities e
            JOIN satcat_staging s ON e.norad_id = s.norad_id
            GROUP BY e.object_type, s.object_type
            ORDER BY e.object_type, s.object_type;
            """
            out.write(f"SQL:\n{q1_sql.strip()}\n\nRaw Output:\n")
            rows1 = await conn.fetch(q1_sql)
            out.write(f" entity_type | satcat_type | count \n")
            out.write(f"-------------+-------------+-------\n")
            for r in rows1:
                out.write(f" {r['entity_type']:<11} | {r['satcat_type']:<11} | {r['count']:>5}\n")
            out.write(f"({len(rows1)} rows)\n\n\n")

            # QUERY 2: satcat_staging breakdown by object_type
            out.write("--- QUERY 2: SATCAT_STAGING BREAKDOWN BY OBJECT_TYPE ---\n")
            q2_sql = """
            SELECT object_type, COUNT(*)
            FROM satcat_staging
            GROUP BY object_type
            ORDER BY COUNT(*) DESC;
            """
            out.write(f"SQL:\n{q2_sql.strip()}\n\nRaw Output:\n")
            rows2 = await conn.fetch(q2_sql)
            out.write(f" object_type | count \n")
            out.write(f"-------------+-------\n")
            for r in rows2:
                out.write(f" {r['object_type']:<11} | {r['count']:>5}\n")
            out.write(f"({len(rows2)} rows)\n\n\n")

            # QUERY 3: ops_status_code distribution in satcat_staging
            out.write("--- QUERY 3: OPS_STATUS_CODE DISTRIBUTION IN SATCAT_STAGING ---\n")
            q3_sql = """
            SELECT ops_status_code, COUNT(*)
            FROM satcat_staging
            GROUP BY ops_status_code
            ORDER BY COUNT(*) DESC;
            """
            out.write(f"SQL:\n{q3_sql.strip()}\n\nRaw Output:\n")
            rows3 = await conn.fetch(q3_sql)
            out.write(f" ops_status_code | count \n")
            out.write(f"-----------------+-------\n")
            for r in rows3:
                code_disp = r['ops_status_code'] if r['ops_status_code'] != "" else "<empty>"
                out.write(f" {code_disp:<15} | {r['count']:>5}\n")
            out.write(f"({len(rows3)} rows)\n\n")

        print(f"Results written to {out_file}", flush=True)

    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(run_task3())
