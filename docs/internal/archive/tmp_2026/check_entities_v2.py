import asyncio
import asyncpg
import json

async def check():
    db_url = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"
    conn = await asyncpg.connect(db_url)

    # 1. Total count
    v2_count = await conn.fetchval("SELECT COUNT(*) FROM entities_v2;")
    v1_count = await conn.fetchval("SELECT COUNT(*) FROM entities;")

    # 2. NORAD ranges
    min_norad = await conn.fetchval("SELECT MIN(norad_id) FROM entities_v2;")
    max_norad = await conn.fetchval("SELECT MAX(norad_id) FROM entities_v2;")
    ge_60k = await conn.fetchval("SELECT COUNT(*) FROM entities_v2 WHERE norad_id >= 60000;")
    ge_100k = await conn.fetchval("SELECT COUNT(*) FROM entities_v2 WHERE norad_id >= 100000;")

    # 3. Raw object types
    raw_types = await conn.fetch("""
        SELECT raw_object_type, object_type, COUNT(*) 
        FROM entities_v2 
        GROUP BY raw_object_type, object_type 
        ORDER BY raw_object_type, object_type;
    """)

    # 4. Source feeds
    sources = await conn.fetch("SELECT source_feed, COUNT(*) FROM entities_v2 GROUP BY source_feed;")

    res = {
        "v1_count": v1_count,
        "v2_count": v2_count,
        "min_norad": min_norad,
        "max_norad": max_norad,
        "ge_60k": ge_60k,
        "ge_100k": ge_100k,
        "raw_types": [dict(r) for r in raw_types],
        "sources": [dict(r) for r in sources]
    }

    with open("d:/Downloads/ephemeris1/tmp/v2_db_report.json", "w") as f:
        json.dump(res, f, indent=2, default=str)

    print("DB CHECK COMPLETE. v2_count =", v2_count, flush=True)
    await conn.close()

if __name__ == "__main__":
    asyncio.run(check())
