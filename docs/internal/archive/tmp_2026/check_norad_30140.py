import asyncio
import asyncpg

async def main():
    conn = await asyncpg.connect("postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    rows = await conn.fetch("""
        SELECT epoch, line1, line2
        FROM tle_history
        WHERE entity_id = (SELECT id FROM entities WHERE norad_id = 30140)
        ORDER BY epoch DESC
        LIMIT 30;
    """)
    print(f"Total TLE rows for NORAD 30140: {len(rows)}")
    for r in rows:
        print(f"Epoch: {r['epoch']} | Line1: {r['line1']} | Line2: {r['line2']}")
    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
