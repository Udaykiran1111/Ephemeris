"""
Verification Script for Test 1 through Test 5 Data.
"""
import asyncio
import asyncpg

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    print("=== EPHEMERIS GROUND TRUTH TEST DATA VERIFICATION ===")

    # KUIPER-00502 and IMAGE
    kuiper = await conn.fetchrow("SELECT id, name, norad_id, object_type, country FROM entities WHERE name LIKE '%KUIPER%' LIMIT 1")
    image = await conn.fetchrow("SELECT id, name, norad_id, object_type, country FROM entities WHERE name LIKE '%IMAGE%' LIMIT 1")
    
    print("Entity KUIPER:", dict(kuiper) if kuiper else "Not found")
    print("Entity IMAGE:", dict(image) if image else "Not found")

    if kuiper and image:
        alerts = await conn.fetch(
            "SELECT id, rule, trigger_value, threshold_value, status, created_at FROM alerts WHERE entity_id IN ($1, $2) OR related_entity_id IN ($1, $2) ORDER BY id DESC LIMIT 10",
            kuiper["id"], image["id"]
        )
        print("\nAlerts for KUIPER / IMAGE:")
        for a in alerts:
            print("  ", dict(a))

        cases = await conn.fetch(
            "SELECT c.id, c.title, c.status, c.created_by, c.created_at FROM cases c JOIN case_alerts ca ON c.id = ca.case_id JOIN alerts a ON ca.alert_id = a.id WHERE a.entity_id IN ($1, $2) OR a.related_entity_id IN ($1, $2) GROUP BY c.id",
            kuiper["id"], image["id"]
        )
        print("\nLinked Cases:")
        for c in cases:
            print("  ", dict(c))

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
