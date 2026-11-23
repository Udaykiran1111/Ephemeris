"""
Bulk entity classification migration script.
Retroactively classifies all entities in the database using the expanded rocket body / debris
heuristic rules in `ingestion.normalize._classify_object_type` and SATCAT data.
"""

import asyncio
import asyncpg
from backend.config import load_settings
from ingestion.normalize import _classify_object_type

async def run_migration():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    
    print("=== STARTING BULK ENTITY RECLASSIFICATION ===")
    entities = await conn.fetch("SELECT id, norad_id, name, object_type FROM entities")
    print(f"Total entities fetched from database: {len(entities)}")
    
    updates = []
    reclassified_count = 0
    
    for e in entities:
        eid, name, current_type = e["id"], e["name"], e["object_type"]
        new_type = _classify_object_type(name)
        
        # Reclassify if currently generic 'payload' or 'unknown' and new_type is specific
        if current_type in ("payload", "unknown") and new_type in ("rocket_body", "debris"):
            updates.append((new_type, eid))
            reclassified_count += 1
            
    print(f"Entities to be reclassified: {reclassified_count}")
    
    if updates:
        await conn.executemany(
            "UPDATE entities SET object_type = $1 WHERE id = $2",
            updates
        )
        print("Successfully updated database records.")
        
    counts = await conn.fetch(
        "SELECT object_type, COUNT(*) AS cnt FROM entities GROUP BY object_type ORDER BY cnt DESC"
    )
    print("\n=== UPDATED ENTITY OBJECT TYPE COUNTS ===")
    for row in counts:
        print(f"  {row['object_type']}: {row['cnt']}")
        
    await conn.close()

if __name__ == "__main__":
    asyncio.run(run_migration())
