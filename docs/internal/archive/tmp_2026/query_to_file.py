import asyncio
import asyncpg
from backend.config import load_settings

async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    
    with open("tmp/query_results.txt", "w", encoding="utf-8") as f:
        f.write("=== ORBIT DECAY ANOMALY ALERTS ===\n")
        alerts = await conn.fetch(
            """
            SELECT a.id, a.entity_id, e.norad_id, e.name, a.trigger_value, a.threshold_value, a.created_at, a.detail
            FROM alerts a
            JOIN entities e ON e.id = a.entity_id
            WHERE a.rule = 'orbit_decay_anomaly'
            ORDER BY a.trigger_value DESC
            LIMIT 20
            """
        )
        for a in alerts:
            f.write(f"Alert #{a['id']}: entity={a['entity_id']} (NORAD {a['norad_id']} {a['name']}) | trigger={a['trigger_value']:.2f} km/day | created={a['created_at']}\n")
            f.write(f"   Detail: {a['detail']}\n")
            
        # Inspect entity 198494 or NORAD 65647
        entity = await conn.fetchrow("SELECT id, norad_id, name FROM entities WHERE norad_id = 65647 OR name ILIKE '%35202%' OR id = 198494")
        if not entity:
            # Pick the top alert entity
            if alerts:
                top_eid = alerts[0]["entity_id"]
                entity = await conn.fetchrow("SELECT id, norad_id, name FROM entities WHERE id = $1", top_eid)
                
        if entity:
            f.write(f"\n=== TLE HISTORY FOR ENTITY {entity['id']} (NORAD {entity['norad_id']} {entity['name']}) ===\n")
            tles = await conn.fetch("SELECT id, epoch, perigee_km, apogee_km, line1, line2 FROM tle_history WHERE entity_id = $1 ORDER BY epoch ASC", entity["id"])
            for t in tles:
                f.write(f"Epoch: {t['epoch']} | Perigee: {t['perigee_km']} km | Apogee: {t['apogee_km']} km\n")
                f.write(f"   Line1: {t['line1']}\n")
                f.write(f"   Line2: {t['line2']}\n")

    await conn.close()
    print("DONE_WRITING")

if __name__ == "__main__":
    asyncio.run(main())
