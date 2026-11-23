import asyncio
import asyncpg
import httpx
import json

async def run():
    print("=== ASYNCPG SATCAT BULK MIGRATION ===", flush=True)
    db_url = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"
    try:
        conn = await asyncpg.connect(db_url, timeout=5.0)
        print("Connected to PostgreSQL via asyncpg!", flush=True)
    except Exception as e:
        print(f"Connection failed: {e}", flush=True)
        return

    # 1. Before breakdown
    rows = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    print("\n1. BEFORE MIGRATION DATABASE BREAKDOWN:", flush=True)
    for r in rows:
        print(f"  {r['object_type']:<15} : {r['count']}", flush=True)

    # 2. Fetch CelesTrak SATCAT catalog
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    satcat_records = []
    
    # Try satcat group endpoints first (fast) and pub/satcat.json
    endpoints = [
        "https://celestrak.org/satcat/records.php?SPECIAL=all&FORMAT=JSON",
        "https://celestrak.org/pub/satcat.json"
    ]

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as http:
        for url in endpoints:
            print(f"Fetching SATCAT from {url}...", flush=True)
            try:
                resp = await http.get(url, headers=headers)
                print(f"HTTP Status: {resp.status_code} | Bytes: {len(resp.content)}", flush=True)
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and len(data) > 0:
                        satcat_records = data
                        print(f"Successfully loaded {len(satcat_records)} SATCAT records!", flush=True)
                        break
            except Exception as fe:
                print(f"Fetch {url} error: {fe}", flush=True)

    # Map CelesTrak object types
    type_map = {
        "PAYLOAD": "payload",
        "ROCKET BODY": "rocket_body",
        "ROCKET STAGE": "rocket_body",
        "DEBRIS": "debris",
        "UNKNOWN": "unknown"
    }

    if satcat_records:
        satcat_map = {}
        for item in satcat_records:
            norad = item.get("NORAD_CAT_ID") or item.get("norad_id")
            raw_type = (item.get("OBJECT_TYPE") or item.get("OBJTYPE") or "").upper().strip()
            if norad and raw_type:
                target_type = type_map.get(raw_type)
                if target_type:
                    satcat_map[int(norad)] = target_type

        print(f"Mapped {len(satcat_map)} NORAD IDs to authoritative SATCAT object types.", flush=True)

        # Perform bulk update using unnest
        norad_ids = list(satcat_map.keys())
        obj_types = list(satcat_map.values())

        res = await conn.execute("""
            UPDATE entities AS e
            SET object_type = v.obj_type
            FROM (
                SELECT unnest($1::int[]) AS norad_id, unnest($2::text[]) AS obj_type
            ) AS v
            WHERE e.norad_id = v.norad_id AND e.object_type != v.obj_type;
        """, norad_ids, obj_types)
        print(f"UPDATE RESULT: {res}", flush=True)

    # Backup pass for any entity not in SATCAT feed but matching name heuristic
    res_deb = await conn.execute("""
        UPDATE entities
        SET object_type = 'debris'
        WHERE (name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' OR name ILIKE '%FRAG %')
          AND object_type != 'debris';
    """)
    print(f"Name Heuristic Debris Update: {res_deb}", flush=True)

    res_rb = await conn.execute("""
        UPDATE entities
        SET object_type = 'rocket_body'
        WHERE (name ILIKE '%R/B%' OR name ILIKE '%ROCKET BODY%' OR name ILIKE '%ROCKET STAGE%'
            OR name ILIKE '%CENTAUR%' OR name ILIKE '%DELTA%' OR name ILIKE '%ATLAS%' OR name ILIKE '%TITAN%' 
            OR name ILIKE '%AGENA%' OR name ILIKE '%SL-%' OR name ILIKE '%BRIZ%' 
            OR name ILIKE '%FREGAT%' OR name ILIKE '%BLOCK %' OR name ILIKE '%CZ-%' 
            OR name ILIKE '%LM-%' OR name ILIKE '%CHANG ZHENG%' OR name ILIKE '%ARIANE%' 
            OR name ILIKE '%SYLDA%' OR name ILIKE '%SPELDA%' OR name ILIKE '%PSLV%' 
            OR name ILIKE '%GSLV%' OR name ILIKE '%H-2%' OR name ILIKE '%H-IIA%' 
            OR name ILIKE '%H-IIB%' OR name ILIKE '%MV %' OR name ILIKE '%SHAVIT%')
          AND object_type != 'debris' AND object_type != 'rocket_body';
    """)
    print(f"Name Heuristic Rocket Body Update: {res_rb}", flush=True)

    # 3. After breakdown
    after_rows = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    print("\n2. AFTER MIGRATION DATABASE BREAKDOWN:", flush=True)
    for r in after_rows:
        print(f"  {r['object_type']:<15} : {r['count']}", flush=True)

    await conn.close()

if __name__ == '__main__':
    asyncio.run(run())
