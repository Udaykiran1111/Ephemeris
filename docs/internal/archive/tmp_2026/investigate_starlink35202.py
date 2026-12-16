import asyncio
import json
import asyncpg
from backend.config import load_settings
from backend.propagation import elements_from_tle

async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    print("=== INVESTIGATING STARLINK-35202 (NORAD 65647) ===")
    
    # 1. Fetch entity
    entity = await conn.fetchrow("SELECT id, norad_id, name, object_type FROM entities WHERE norad_id = 65647 OR name ILIKE '%35202%'")
    if not entity:
        print("Entity not found by NORAD 65647, searching all entities for 35202...")
        entity = await conn.fetchrow("SELECT id, norad_id, name, object_type FROM entities WHERE name ILIKE '%35202%'")
    
    if not entity:
        print("No entity found matching 35202. Listing recent decay alerts instead...")
        alerts = await conn.fetch("SELECT a.id, a.entity_id, e.norad_id, e.name, a.trigger_value, a.threshold_value, a.created_at FROM alerts a JOIN entities e ON e.id = a.entity_id WHERE a.rule = 'orbit_decay_anomaly' ORDER BY a.trigger_value DESC LIMIT 10")
        for al in alerts:
            print(dict(al))
        await conn.close()
        return

    print(f"Entity found: ID={entity['id']}, NORAD={entity['norad_id']}, Name={entity['name']}")
    
    # 2. Fetch all TLE history rows for this entity
    rows = await conn.fetch(
        """
        SELECT id, epoch, inclination_deg, eccentricity, apogee_km, perigee_km, line1, line2, fetched_at, raw_payload
        FROM tle_history
        WHERE entity_id = $1
        ORDER BY epoch ASC
        """,
        entity["id"]
    )
    print(f"\nFound {len(rows)} TLE history rows for entity_id={entity['id']}:")
    for r in rows:
        recomputed = elements_from_tle(r["line1"], r["line2"])
        diff_perigee = abs(recomputed["perigee_km"] - (r["perigee_km"] or 0))
        print(f"Epoch: {r['epoch']} | Stored Perigee: {r['perigee_km']:.2f} km | Recomputed: {recomputed['perigee_km']:.2f} km | Diff: {diff_perigee:.4f} | Apogee: {r['apogee_km']:.2f} km")
        print(f"  Line1: {r['line1']}")
        print(f"  Line2: {r['line2']}")
        print("---")
        
    # 3. Fetch alerts for this entity
    alerts = await conn.fetch("SELECT id, rule, trigger_value, threshold_value, created_at, detail FROM alerts WHERE entity_id = $1", entity["id"])
    print(f"\nAlerts for entity {entity['id']}: {len(alerts)}")
    for a in alerts:
        print(f"Alert #{a['id']}: rule={a['rule']} trigger={a['trigger_value']} threshold={a['threshold_value']} created={a['created_at']} detail={a['detail']}")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
