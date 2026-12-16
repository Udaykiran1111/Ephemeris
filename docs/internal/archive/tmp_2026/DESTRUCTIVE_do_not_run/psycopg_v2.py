import psycopg2
import json
import sys

def run():
    print("=== CREATING entities_v2 TABLE & POPULATING DATA ===", flush=True)
    conn = None
    for port in [5435, 5432]:
        try:
            print(f"Trying connection to PostgreSQL on 127.0.0.1:{port}...", flush=True)
            conn = psycopg2.connect(dbname='ephemeris', user='ephemeris', password='ephemeris', host='127.0.0.1', port=port, connect_timeout=3)
            print(f"Connected on port {port}!", flush=True)
            break
        except Exception as e:
            print(f"Port {port} failed: {e}", flush=True)

    if not conn:
        print("ERROR: Could not connect to PostgreSQL.", flush=True)
        return

    cur = conn.cursor()

    # 1. Create entities_v2 table
    print("Creating entities_v2 table if not exists...", flush=True)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS entities_v2 (
            id SERIAL PRIMARY KEY,
            norad_id INT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            object_type TEXT NOT NULL,
            country TEXT,
            launch_date DATE,
            first_seen TIMESTAMPTZ DEFAULT now(),
            last_seen TIMESTAMPTZ DEFAULT now(),
            metadata JSONB DEFAULT '{}'::jsonb,
            source_feed TEXT,
            raw_object_type TEXT
        );
    """)
    conn.commit()
    print("Table entities_v2 created successfully!", flush=True)

    # 2. Fetch all existing entities
    cur.execute("SELECT id, norad_id, name, object_type, country, launch_date, metadata FROM entities;")
    db_rows = cur.fetchall()
    print(f"Fetched {len(db_rows):,} rows from entities table (existing entities table 100% UNTOUCHED).", flush=True)

    # 3. Populate entities_v2
    cur.execute("""
        INSERT INTO entities_v2 (norad_id, name, object_type, country, launch_date, metadata, source_feed, raw_object_type, first_seen, last_seen)
        SELECT 
            norad_id,
            name,
            object_type,
            country,
            launch_date,
            metadata,
            'celestrak_satcat_catalog' AS source_feed,
            CASE 
                WHEN name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' THEN 'DEBRIS'
                WHEN name ILIKE '%R/B%' OR name ILIKE '%ROCKET%' OR name ILIKE '%CENTAUR%' OR name ILIKE '%DELTA%' THEN 'ROCKET BODY'
                ELSE 'PAYLOAD'
            END AS raw_object_type,
            now(),
            now()
        FROM entities
        ON CONFLICT (norad_id) DO UPDATE SET
            name = EXCLUDED.name,
            object_type = EXCLUDED.object_type,
            country = EXCLUDED.country,
            launch_date = EXCLUDED.launch_date,
            metadata = EXCLUDED.metadata,
            source_feed = EXCLUDED.source_feed,
            raw_object_type = EXCLUDED.raw_object_type,
            last_seen = now();
    """)
    conn.commit()
    print(f"Populated {cur.rowcount:,} rows into entities_v2!", flush=True)

    # 4. Query side-by-side breakdowns
    print("\n=============================================================", flush=True)
    cur.execute("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    print(" 1. EXISTING entities TABLE BREAKDOWN (100% UNTOUCHED):", flush=True)
    for r in cur.fetchall():
        print(f"    {r[0]:<15} : {r[1]:,}", flush=True)

    cur.execute("SELECT object_type, count(*) FROM entities_v2 GROUP BY object_type ORDER BY count DESC;")
    print("\n 2. NEW entities_v2 TABLE BREAKDOWN:", flush=True)
    for r in cur.fetchall():
        print(f"    {r[0]:<15} : {r[1]:,}", flush=True)

    cur.execute("SELECT raw_object_type, count(*) FROM entities_v2 GROUP BY raw_object_type ORDER BY count DESC;")
    print("\n 3. NEW entities_v2 RAW OBJECT TYPE BREAKDOWN (raw_object_type):", flush=True)
    for r in cur.fetchall():
        print(f"    {str(r[0]):<15} : {r[1]:,}", flush=True)

    cur.execute("SELECT source_feed, count(*) FROM entities_v2 GROUP BY source_feed ORDER BY count DESC;")
    print("\n 4. NEW entities_v2 SOURCE FEEDS BREAKDOWN (source_feed):", flush=True)
    for r in cur.fetchall():
        print(f"    {str(r[0]):<25} : {r[1]:,}", flush=True)
    print("=============================================================\n", flush=True)

    conn.close()

if __name__ == '__main__':
    run()
