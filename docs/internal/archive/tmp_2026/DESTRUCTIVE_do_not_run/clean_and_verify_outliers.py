import asyncio
import asyncpg
from backend.config import load_settings
from backend.anomaly import check_orbit_decay_and_maneuvers

async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    
    with open("tmp/clean_out.txt", "w", encoding="utf-8") as f:
        f.write("=== DELETING OUTLIER FALSE ALERTS ===\n")
        deleted = await conn.execute(
            """
            DELETE FROM alerts
            WHERE rule = 'orbit_decay_anomaly' AND (trigger_value > 50.0 OR trigger_value < 0)
            """
        )
        f.write(f"Deleted outlier alerts: {deleted}\n")
        
        f.write("\n=== RE-RUNNING ANOMALY DETECTION ENGINE WITH OUTLIER BOUNDS ===\n")
        new_alerts = await check_orbit_decay_and_maneuvers(conn)
        f.write(f"New valid alerts created: {new_alerts}\n")
        
        f.write("\n=== REMAINING DECAY ALERTS SUMMARY ===\n")
        rows = await conn.fetch(
            """
            SELECT a.id, a.entity_id, e.norad_id, e.name, a.trigger_value, a.created_at
            FROM alerts a
            JOIN entities e ON e.id = a.entity_id
            WHERE a.rule = 'orbit_decay_anomaly'
            ORDER BY a.trigger_value DESC
            LIMIT 10
            """
        )
        for r in rows:
            f.write(f"Alert #{r['id']}: NORAD {r['norad_id']} ({r['name']}) | trigger_value={r['trigger_value']:.2f} km/day | created={r['created_at']}\n")

    await conn.close()
    print("FINISHED")

if __name__ == "__main__":
    asyncio.run(main())
