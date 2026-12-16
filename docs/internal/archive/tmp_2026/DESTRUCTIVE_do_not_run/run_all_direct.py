import asyncio
import asyncpg
from backend.config import load_settings
from backend.anomaly import check_orbit_decay_and_maneuvers
from backend.reports import build_situation_report

async def main():
    print("Connecting to Postgres...")
    conn = await asyncpg.connect("postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris", timeout=5)
    
    print("\n--- 1. DELETING FALSE OUTLIER ALERTS ---")
    res1 = await conn.execute("DELETE FROM alerts WHERE rule = 'orbit_decay_anomaly' AND (trigger_value > 50.0 OR trigger_value < 0)")
    print(f"Deleted outlier alerts: {res1}")
    
    print("\n--- 2. BULK RECLASSIFYING ENTITIES IN DB ---")
    entities = await conn.fetch("SELECT id, norad_id, name, object_type FROM entities")
    print(f"Fetched {len(entities):,} entities from database.")
    
    from ingestion.normalize import _classify_object_type
    updates = []
    for e in entities:
        new_type = _classify_object_type(e["name"])
        if e["object_type"] in ("payload", "unknown") and new_type in ("rocket_body", "debris"):
            updates.append((new_type, e["id"]))
            
    if updates:
        await conn.executemany("UPDATE entities SET object_type = $1 WHERE id = $2", updates)
        print(f"Updated {len(updates):,} entity classifications to rocket_body / debris.")
        
    counts = await conn.fetch("SELECT object_type, COUNT(*) AS cnt FROM entities GROUP BY object_type ORDER BY cnt DESC")
    print("\nUpdated Object Type Counts:")
    for row in counts:
        print(f"  {row['object_type']}: {row['cnt']:,}")
        
    print("\n--- 3. RE-RUNNING ANOMALY DETECTOR WITH SANITY BOUNDS ---")
    new_alerts = await check_orbit_decay_and_maneuvers(conn)
    print(f"New valid anomaly alerts written: {new_alerts}")
    
    print("\n--- 4. GENERATING REDESIGNED PDF SITUATION REPORT ---")
    pdf_bytes = await build_situation_report(conn, hours=24)
    out_pdf = "tmp/situation_report_redesign.pdf"
    with open(out_pdf, "wb") as f:
        f.write(pdf_bytes)
    print(f"Redesigned PDF Report successfully generated: {out_pdf} ({len(pdf_bytes):,} bytes)")
    
    await conn.close()
    print("\nALL_DIRECT_TASKS_COMPLETED_SUCCESSFULLY")

if __name__ == "__main__":
    asyncio.run(main())
