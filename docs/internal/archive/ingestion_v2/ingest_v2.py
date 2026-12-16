import asyncio
import asyncpg
import httpx
import json
from datetime import datetime, timezone

def log(msg: str):
    print(msg, flush=True)
    with open("ingest_v2.log", "a") as f:
        f.write(msg + "\n")

def map_satcat_type(raw_type: str) -> str:
    if not raw_type:
        return "unknown"
    t = raw_type.upper().strip()
    if "PAYLOAD" in t or t == "PAY":
        return "payload"
    elif "ROCKET" in t or "R/B" in t or "STAGE" in t:
        return "rocket_body"
    elif "DEBRIS" in t or "DEB" in t:
        return "debris"
    elif t in ("UNK", "UNKNOWN"):
        return "unknown"
    return "payload"

async def create_entities_v2_table(conn: asyncpg.Connection):
    log("Creating entities_v2 table if not exists...")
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
    log("entities_v2 table ready!")

async def ingest_full_satcat_v2():
    with open("ingest_v2.log", "w") as f:
        f.write("=== INGEST V2 START ===\n")
        
    db_url = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"
    log("Connecting to PostgreSQL on 127.0.0.1:5435...")
    conn = await asyncpg.connect(db_url)

    await create_entities_v2_table(conn)

    # CelesTrak SATCAT JSON endpoints
    satcat_records = []
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    # 1. Try SPECIAL=all endpoint
    urls = [
        "https://celestrak.org/satcat/records.php?SPECIAL=all&FORMAT=JSON",
        "https://celestrak.org/pub/satcat.json"
    ]

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as http:
        for u in urls:
            log(f"Fetching SATCAT from {u}...")
            try:
                resp = await http.get(u, headers=headers)
                log(f"HTTP Status: {resp.status_code} | Bytes: {len(resp.content):,}")
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and len(data) > 0:
                        satcat_records = data
                        log(f"Successfully loaded {len(satcat_records):,} SATCAT records!")
                        break
            except Exception as e:
                log(f"Fetch {u} error: {e}")

    # Fallback to group endpoints if needed
    if not satcat_records:
        log("Fallback: Fetching CelesTrak group SATCAT endpoints...")
        groups = [
            "active", "stations", "last-30-days", "starlink", "science", "geostationary", 
            "cosmos-1408-debris", "fengyun-1c-debris", "iridium-33-debris", "cosmos-2251-debris"
        ]
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as http:
            for g in groups:
                url = f"https://celestrak.org/satcat/records.php?GROUP={g}&FORMAT=JSON"
                try:
                    resp = await http.get(url, headers=headers)
                    log(f"Group '{g}' status: {resp.status_code} | bytes: {len(resp.content)}")
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, list):
                            satcat_records.extend(data)
                except Exception as ge:
                    log(f"Group '{g}' fetch error: {ge}")

    # Also merge entities currently in the database so no existing entity is lost!
    log("\nFetching existing entities from database to ensure 100% norad_id merge coverage...")
    db_entities = await conn.fetch("SELECT norad_id, name, object_type, country, launch_date, metadata FROM entities;")
    log(f"Fetched {len(db_entities):,} existing entities from database.")

    db_entity_map = {r['norad_id']: r for r in db_entities}

    # Build merged catalog by norad_id
    merged_entities = {}

    # First add all CelesTrak SATCAT records
    for item in satcat_records:
        norad_id = item.get("NORAD_CAT_ID") or item.get("norad_id")
        if not norad_id:
            continue
        try:
            norad_int = int(norad_id)
        except ValueError:
            continue

        obj_name = (item.get("OBJECT_NAME") or item.get("name") or f"SATCAT-{norad_int}").strip()
        raw_type = (item.get("OBJECT_TYPE") or item.get("OBJTYPE") or "").strip()
        mapped_type = map_satcat_type(raw_type)
        owner = item.get("OWNER") or item.get("country") or None

        ld_str = item.get("LAUNCH_DATE")
        ld_val = None
        if ld_str:
            try:
                ld_val = datetime.strptime(ld_str, "%Y-%m-%d").date()
            except Exception:
                ld_val = None

        merged_entities[norad_int] = {
            "norad_id": norad_int,
            "name": obj_name,
            "object_type": mapped_type,
            "country": owner,
            "launch_date": ld_val,
            "metadata": json.dumps({"satcat_data": item}),
            "source_feed": "celestrak_satcat",
            "raw_object_type": raw_type or "UNKNOWN"
        }

    # Next merge any DB entity not in SATCAT, keeping their existing data
    for norad_int, db_rec in db_entity_map.items():
        if norad_int not in merged_entities:
            # Name heuristic for raw fallback
            raw_t = "PAYLOAD"
            name_u = (db_rec['name'] or '').upper()
            if "DEB" in name_u:
                raw_t = "DEBRIS"
            elif "R/B" in name_u or "ROCKET" in name_u:
                raw_t = "ROCKET BODY"

            merged_entities[norad_int] = {
                "norad_id": norad_int,
                "name": db_rec['name'],
                "object_type": db_rec['object_type'],
                "country": db_rec['country'],
                "launch_date": db_rec['launch_date'],
                "metadata": json.dumps(db_rec['metadata']) if db_rec['metadata'] else '{}',
                "source_feed": "db_entities_merge",
                "raw_object_type": raw_t
            }

    log(f"\nTotal merged entities ready for entities_v2: {len(merged_entities):,}")

    norad_ids = [e["norad_id"] for e in merged_entities.values()]
    names = [e["name"] for e in merged_entities.values()]
    object_types = [e["object_type"] for e in merged_entities.values()]
    countries = [e["country"] for e in merged_entities.values()]
    launch_dates = [e["launch_date"] for e in merged_entities.values()]
    metadatas = [e["metadata"] for e in merged_entities.values()]
    source_feeds = [e["source_feed"] for e in merged_entities.values()]
    raw_object_types = [e["raw_object_type"] for e in merged_entities.values()]

    log(f"Bulk inserting {len(norad_ids):,} entities into entities_v2...")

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

    # Compare breakdowns
    rows_old = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    rows_v2 = await conn.fetch("SELECT object_type, count(*) FROM entities_v2 GROUP BY object_type ORDER BY count DESC;")
    rows_v2_raw = await conn.fetch("SELECT raw_object_type, count(*) FROM entities_v2 GROUP BY raw_object_type ORDER BY count DESC;")
    rows_v2_feed = await conn.fetch("SELECT source_feed, count(*) FROM entities_v2 GROUP BY source_feed ORDER BY count DESC;")

    log("\n--- 1. EXISTING entities TABLE BREAKDOWN ---")
    for r in rows_old:
        log(f"  {r['object_type']:<15} : {r['count']:,}")

    log("\n--- 2. NEW entities_v2 TABLE BREAKDOWN ---")
    for r in rows_v2:
        log(f"  {r['object_type']:<15} : {r['count']:,}")

    log("\n--- 3. RAW OBJECT TYPES IN entities_v2 ---")
    for r in rows_v2_raw:
        log(f"  {str(r['raw_object_type']):<15} : {r['count']:,}")

    log("\n--- 4. SOURCE FEEDS IN entities_v2 ---")
    for r in rows_v2_feed:
        log(f"  {str(r['source_feed']):<20} : {r['count']:,}")

    await conn.close()

if __name__ == '__main__':
    asyncio.run(ingest_full_satcat_v2())
