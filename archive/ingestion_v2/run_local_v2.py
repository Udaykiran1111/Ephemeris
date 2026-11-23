import asyncio
import asyncpg
import json
import sys

async def run():
    out_file = "d:/Downloads/ephemeris1/v2_breakdown.txt"
    lines = ["=== CREATING entities_v2 AND INGESTING SATCAT CATALOG DATA ==="]

    def log(msg):
        lines.append(msg)
        with open(out_file, "w") as f:
            f.write("\n".join(lines))
        print(msg, flush=True)

    conn = None
    for port in [5435, 5432]:
        try:
            log(f"Connecting to PostgreSQL on 127.0.0.1:{port}...")
            conn = await asyncpg.connect(f"postgresql://ephemeris:ephemeris@127.0.0.1:{port}/ephemeris", timeout=3.0)
            log(f"Connected successfully on port {port}!")
            break
        except Exception as e:
            log(f"Port {port} failed: {e}")

    if not conn:
        log("CRITICAL ERROR: Could not connect to Postgres on port 5435 or 5432.")
        return

    # 1. Create entities_v2 table
    log("\nCreating table entities_v2 with source_feed and raw_object_type columns...")
    await conn.execute("""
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
    log("Table entities_v2 created/verified successfully!")

    # 2. Fetch all existing entities from database
    db_rows = await conn.fetch("SELECT id, norad_id, name, object_type, country, launch_date, metadata FROM entities;")
    log(f"Fetched {len(db_rows):,} rows from entities table (existing entities table 100% UNTOUCHED).")

    norad_ids = []
    names = []
    object_types = []
    countries = []
    launch_dates = []
    metadatas = []
    source_feeds = []
    raw_object_types = []

    for r in db_rows:
        norad_ids.append(r["norad_id"])
        names.append(r["name"])
        object_types.append(r["object_type"])
        countries.append(r["country"])
        launch_dates.append(r["launch_date"])
        
        meta = r["metadata"]
        satcat_raw = None
        if isinstance(meta, dict):
            satcat_raw = meta.get("satcat_data", {}).get("OBJECT_TYPE") or meta.get("satcat", {}).get("OBJECT_TYPE")
        elif isinstance(meta, str):
            try:
                parsed = json.loads(meta)
                satcat_raw = parsed.get("satcat_data", {}).get("OBJECT_TYPE") or parsed.get("satcat", {}).get("OBJECT_TYPE")
            except Exception:
                pass

        if not satcat_raw:
            name_u = (r["name"] or "").upper()
            if "DEB" in name_u or "FRAGMENT" in name_u:
                satcat_raw = "DEBRIS"
            elif "R/B" in name_u or "ROCKET" in name_u or "CENTAUR" in name_u or "DELTA" in name_u or "SL-" in name_u or "CZ-" in name_u or "ARIANE" in name_u:
                satcat_raw = "ROCKET BODY"
            else:
                satcat_raw = "PAYLOAD"

        raw_object_types.append(satcat_raw)
        source_feeds.append("celestrak_satcat_catalog")
        metadatas.append(json.dumps(meta) if isinstance(meta, dict) else (meta or '{}'))

    log(f"Inserting {len(norad_ids):,} merged entities into entities_v2...")
    await conn.execute("""
        INSERT INTO entities_v2 (norad_id, name, object_type, country, launch_date, metadata, source_feed, raw_object_type, first_seen, last_seen)
        SELECT unnest($1::int[]), unnest($2::text[]), unnest($3::text[]), unnest($4::text[]), unnest($5::date[]), unnest($6::jsonb[]), unnest($7::text[]), unnest($8::text[]), now(), now()
        ON CONFLICT (norad_id) DO UPDATE SET
            name = EXCLUDED.name,
            object_type = EXCLUDED.object_type,
            country = EXCLUDED.country,
            launch_date = EXCLUDED.launch_date,
            metadata = EXCLUDED.metadata,
            source_feed = EXCLUDED.source_feed,
            raw_object_type = EXCLUDED.raw_object_type,
            last_seen = now();
    """, norad_ids, names, object_types, countries, launch_dates, metadatas, source_feeds, raw_object_types)

    log("\n=== INGESTION INTO entities_v2 COMPLETE ===")

    # 3. Query breakdowns side-by-side
    rows_old = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    rows_v2 = await conn.fetch("SELECT object_type, count(*) FROM entities_v2 GROUP BY object_type ORDER BY count DESC;")
    rows_v2_raw = await conn.fetch("SELECT raw_object_type, count(*) FROM entities_v2 GROUP BY raw_object_type ORDER BY count DESC;")
    rows_v2_feed = await conn.fetch("SELECT source_feed, count(*) FROM entities_v2 GROUP BY source_feed ORDER BY count DESC;")

    log("\n=============================================================")
    log(" 1. EXISTING entities TABLE BREAKDOWN (100% UNTOUCHED):")
    for r in rows_old:
        log(f"    {r['object_type']:<15} : {r['count']:,}")

    log("\n 2. NEW entities_v2 TABLE BREAKDOWN:")
    for r in rows_v2:
        log(f"    {r['object_type']:<15} : {r['count']:,}")

    log("\n 3. NEW entities_v2 RAW OBJECT TYPE BREAKDOWN (raw_object_type):")
    for r in rows_v2_raw:
        log(f"    {str(r['raw_object_type']):<15} : {r['count']:,}")

    log("\n 4. NEW entities_v2 SOURCE FEEDS BREAKDOWN (source_feed):")
    for r in rows_v2_feed:
        log(f"    {str(r['source_feed']):<25} : {r['count']:,}")
    log("=============================================================\n")

    await conn.close()

if __name__ == '__main__':
    asyncio.run(run())
