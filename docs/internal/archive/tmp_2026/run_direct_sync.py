import asyncio
import os
import asyncpg
from backend.config import load_settings

async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url, timeout=3)
    
    filepath = "tmp/sync_out.txt"
    f = open(filepath, "w", encoding="utf-8")
    
    # 1. object_type query
    counts = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    f.write("=== OBJECT TYPE COUNTS ===\n")
    for r in counts:
        f.write(f"  {r['object_type']}: {r['count']:,}\n")
    f.write("\n")
    f.flush()
    os.fsync(f.fileno())
    
    # 2. day-bucketed query for orbit_decay_anomaly
    days = await conn.fetch("SELECT date_trunc('day', created_at) AS day, count(*) FROM alerts WHERE rule = 'orbit_decay_anomaly' GROUP BY day ORDER BY day;")
    f.write("=== DAY-BUCKETED DECAY ALERTS ===\n")
    for r in days:
        f.write(f"  {r['day'].strftime('%Y-%m-%d')}: {r['count']}\n")
    f.flush()
    os.fsync(f.fileno())
    
    await conn.close()
    f.close()
    print("SYNC_OUT_COMPLETE")

if __name__ == "__main__":
    asyncio.run(main())
