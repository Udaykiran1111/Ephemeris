import asyncio
import asyncpg
import httpx
import json
from datetime import datetime

def log(msg: str):
    print(msg, flush=True)
    with open("d:/Downloads/ephemeris1/tmp/v2_out.txt", "a") as f:
        f.write(msg + "\n")

def map_satcat_type(raw_type: str, name: str) -> str:
    if not raw_type:
        raw_type = ""
    t = raw_type.upper().strip()
    if "PAYLOAD" in t or t == "PAY":
        return "payload"
    elif "ROCKET" in t or "R/B" in t or "STAGE" in t:
        return "rocket_body"
    elif "DEBRIS" in t or "DEB" in t:
        return "debris"

    u_name = (name or "").upper()
    if "DEB" in u_name or "DEBRIS" in u_name or "FRAGMENT" in u_name:
        return "debris"
    if "R/B" in u_name or "ROCKET" in u_name or "CENTAUR" in u_name or "DELTA" in u_name or "SL-" in u_name or "CZ-" in u_name or "ARIANE" in u_name:
        return "rocket_body"

    return "payload"

async def fetch_group_satcat(http: httpx.AsyncClient, group: str) -> list[dict]:
    url = f"https://celestrak.org/satcat/records.php?GROUP={group}&FORMAT=JSON"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        resp = await http.get(url, headers=headers, timeout=2.5)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []

async def run():
    with open("d:/Downloads/ephemeris1/tmp/v2_out.txt", "w") as f:
        f.write("=== CREATING entities_v2 AND INGESTING SATCAT CATALOG ===\n")

    log("Connecting to PostgreSQL 127.0.0.1:5435...")
    db_url = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"
    conn = await asyncpg.connect(db_url)

    # 1. Create entities_v2 table
    log("Creating entities_v2 table with source_feed and raw_object_type columns...")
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
    log("entities_v2 table created/verified successfully!")

    # 2. Fetch CelesTrak group SATCAT APIs concurrently
    groups = [
        "active", "stations", "last-30-days", "starlink", "science", "geostationary", 
        "debris", "cosmos-1408-debris", "fengyun-1c-debris", "iridium-33-debris", "cosmos-2251-debris"
    ]
    
    satcat_map = {}

    log("Fetching CelesTrak group SATCAT records concurrently...")
    async with httpx.AsyncClient(follow_redirects=True) as http:
        tasks = [fetch_group_satcat(http, g) for g in groups]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for res in results:
            if isinstance(res, list):
                for item in res:
                    norad = item.get("NORAD_CAT_ID") or item.get("norad_id")
                    if norad:
                        try:
                            satcat_map[int(norad)] = item
                        except ValueError:
                            pass

    log(f"Loaded {len(satcat_map):,} SATCAT records from CelesTrak group APIs.")

    # 3. Fetch existing entities from database
    db_rows = await conn.fetch("SELECT id, norad_id, name, object_type, country, launch_date, metadata FROM entities;")
    log(f"Fetched {len(db_rows):,} existing entities from entities table.")

    merged_list = []
    seen_norads = set()

    for r in db_rows:
        norad_id = r["norad_id"]
        seen_norads.add(norad_id)

        sat_item = satcat_map.get(norad_id, {})
        raw_type = sat_item.get("OBJECT_TYPE") or sat_item.get("OBJTYPE") or ""
        
        if raw_type:
            mapped_t = map_satcat_type(raw_type, r["name"])
            feed = "celestrak_satcat_group"
        else:
            mapped_t = r["object_type"]
            raw_t_guess = "PAYLOAD"
            name_u = (r["name"] or "").upper()
            if "DEB" in name_u: raw_t_guess = "DEBRIS"
            elif "R/B" in name_u or "ROCKET" in name_u: raw_t_guess = "ROCKET BODY"
            raw_type = raw_t_guess
            feed = "db_entities_merge"

        country_val = sat_item.get("OWNER") or r["country"] or None
        ld_str = sat_item.get("LAUNCH_DATE")
        ld_val = r["launch_date"]
        if ld_str:
            try:
                ld_val = datetime.strptime(ld_str, "%Y-%m-%d").date()
            except Exception:
                pass

        meta_val = json.dumps(r["metadata"]) if r["metadata"] else json.dumps({"satcat": sat_item})

        merged_list.append((
            norad_id, r["name"], mapped_t, country_val, ld_val, meta_val, feed, raw_type
        ))

    for norad_id, sat_item in satcat_map.items():
        if norad_id not in seen_norads:
            seen_norads.add(norad_id)
            obj_name = (sat_item.get("OBJECT_NAME") or f"SATCAT-{norad_id}").strip()
            raw_type = sat_item.get("OBJECT_TYPE") or ""
            mapped_t = map_satcat_type(raw_type, obj_name)
            owner = sat_item.get("OWNER") or None
            ld_str = sat_item.get("LAUNCH_DATE")
            ld_val = None
            if ld_str:
                try:
                    ld_val = datetime.strptime(ld_str, "%Y-%m-%d").date()
                except Exception:
                    pass

            merged_list.append((
                norad_id, obj_name, mapped_t, owner, ld_val, json.dumps({"satcat": sat_item}), "celestrak_satcat_new", raw_type
            ))

    log(f"Total merged entity records to populate into entities_v2: {len(merged_list):,}")

    norad_ids = [m[0] for m in merged_list]
    names = [m[1] for m in merged_list]
    obj_types = [m[2] for m in merged_list]
    countries = [m[3] for m in merged_list]
    launch_dates = [m[4] for m in merged_list]
    metadatas = [m[5] for m in merged_list]
    feeds = [m[6] for m in merged_list]
    raw_types = [m[7] for m in merged_list]

    log("Executing bulk unnest INSERT into entities_v2...")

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
    """, norad_ids, names, obj_types, countries, launch_dates, metadatas, feeds, raw_types)

    log("\n=== POPULATION OF entities_v2 SUCCESSFUL ===")

    old_counts = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    v2_counts = await conn.fetch("SELECT object_type, count(*) FROM entities_v2 GROUP BY object_type ORDER BY count DESC;")
    raw_counts = await conn.fetch("SELECT raw_object_type, count(*) FROM entities_v2 GROUP BY raw_object_type ORDER BY count DESC;")
    feed_counts = await conn.fetch("SELECT source_feed, count(*) FROM entities_v2 GROUP BY source_feed ORDER BY count DESC;")

    log("\n=============================================================")
    log(" 1. EXISTING entities TABLE BREAKDOWN (UNTOUCHED):")
    for r in old_counts:
        log(f"    {r['object_type']:<15} : {r['count']:,}")

    log("\n 2. NEW entities_v2 TABLE BREAKDOWN:")
    for r in v2_counts:
        log(f"    {r['object_type']:<15} : {r['count']:,}")

    log("\n 3. NEW entities_v2 RAW OBJECT TYPE BREAKDOWN:")
    for r in raw_counts:
        log(f"    {str(r['raw_object_type']):<15} : {r['count']:,}")

    log("\n 4. NEW entities_v2 SOURCE FEEDS BREAKDOWN:")
    for r in feed_counts:
        log(f"    {str(r['source_feed']):<25} : {r['count']:,}")
    log("=============================================================\n")

    await conn.close()

if __name__ == '__main__':
    asyncio.run(run())
