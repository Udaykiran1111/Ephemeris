import asyncio
import asyncpg

async def main():
    log_file = "d:/Downloads/ephemeris1/tmp/migration_result.txt"
    f = open(log_file, "w", encoding="utf-8")
    f.write("=== BULK RECLASSIFICATION MIGRATION ===\n")
    f.flush()
    
    conn = None
    urls = [
        "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris",
        "postgresql://ephemeris:ephemeris@localhost:5435/ephemeris"
    ]
    
    for url in urls:
        try:
            f.write(f"Connecting to {url}...\n")
            f.flush()
            conn = await asyncpg.connect(url, timeout=5)
            f.write("Connected successfully!\n")
            f.flush()
            break
        except Exception as e:
            f.write(f"Connection failed to {url}: {e}\n")
            f.flush()
            
    if not conn:
        f.write("Failed to connect to database on any URL.\n")
        f.close()
        return

    # 1. Reclassify Rocket Bodies
    res1 = await conn.execute(
        """
        UPDATE entities
        SET object_type = 'rocket_body'
        WHERE object_type IN ('payload','unknown')
          AND (
            name ~* 'R/B' OR name ~* 'ROCKET BODY' OR name ~* 'ROCKET STAGE'
            OR name ~* 'CENTAUR' OR name ~* 'DELTA' OR name ~* 'ATLAS' OR name ~* 'TITAN'
            OR name ~* 'SL-' OR name ~* 'BRIZ' OR name ~* 'FREGAT' OR name ~* 'BLOCK '
            OR name ~* 'CZ-' OR name ~* 'LM-' OR name ~* 'CHANG ZHENG' OR name ~* 'ARIANE'
            OR name ~* 'PSLV' OR name ~* 'GSLV' OR name ~* 'H-2' OR name ~* 'H-IIA' OR name ~* 'SHAVIT'
          )
        """
    )
    f.write(f"Updated Rocket Bodies: {res1}\n")
    f.flush()
    
    # 2. Reclassify Debris
    res2 = await conn.execute(
        """
        UPDATE entities
        SET object_type = 'debris'
        WHERE object_type IN ('payload','unknown')
          AND (name ~* ' DEB' OR name ~* 'DEBRIS' OR name ~* 'FRAGMENT' OR name ~* 'FRAG ')
        """
    )
    f.write(f"Updated Debris: {res2}\n")
    f.flush()
    
    # 3. Clean outlier false alerts
    res3 = await conn.execute(
        "DELETE FROM alerts WHERE rule = 'orbit_decay_anomaly' AND (trigger_value > 50.0 OR trigger_value < 0)"
    )
    f.write(f"Deleted outlier decay alerts: {res3}\n")
    f.flush()
    
    # 4. Object type distribution
    counts = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC")
    f.write("\n=== UPDATED OBJECT TYPE COUNTS ===\n")
    for r in counts:
        f.write(f"  {r['object_type']}: {r['count']:,}\n")
    f.flush()

    await conn.close()
    f.write("MIGRATION_COMPLETE_SUCCESSFULLY\n")
    f.close()
    print("MIGRATION_COMPLETE")

if __name__ == "__main__":
    asyncio.run(main())
