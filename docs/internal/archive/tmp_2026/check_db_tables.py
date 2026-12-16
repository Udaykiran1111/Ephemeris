import asyncio
import asyncpg
import json
from backend.config import load_settings

async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    
    tables = await conn.fetch("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' 
        ORDER BY table_name;
    """)
    t_names = [t["table_name"] for t in tables]
    print(f"Database Tables: {t_names}", flush=True)
    
    out = {"tables": t_names}
    
    if "entities" in t_names:
        ent_cnt = await conn.fetchval("SELECT COUNT(*) FROM entities")
        ent_types = await conn.fetch("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC")
        out["entities"] = {
            "count": ent_cnt,
            "types": {r["object_type"]: r["count"] for r in ent_types}
        }
        
    if "entities_v2" in t_names:
        v2_cnt = await conn.fetchval("SELECT COUNT(*) FROM entities_v2")
        v2_pairs = await conn.fetch("SELECT raw_object_type, object_type, COUNT(*) FROM entities_v2 GROUP BY raw_object_type, object_type ORDER BY raw_object_type, object_type")
        out["entities_v2"] = {
            "count": v2_cnt,
            "pairs": [{"raw": r["raw_object_type"], "type": r["object_type"], "count": r["count"]} for r in v2_pairs]
        }

    with open("d:/Downloads/ephemeris1/tmp/db_state.json", "w") as f:
        json.dump(out, f, indent=2)
        
    await conn.close()
    print("DB Check Completed.", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
