import time
import asyncio
import asyncpg
from backend.propagation import propagate_positions_vectorized

async def main():
    conn = await asyncpg.connect("postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    
    # Fetch active TLEs
    rows = await conn.fetch("""
        SELECT e.id as entity_id, e.norad_id, e.name, e.object_type, t.line1, t.line2
        FROM entities e
        JOIN tle_history t ON t.entity_id = e.id
        WHERE t.epoch = (SELECT MAX(epoch) FROM tle_history WHERE entity_id = e.id)
          AND (e.object_type = 'payload' AND e.ops_status_code IN ('+', 'P', 'B', 'X') AND e.decay_date IS NULL)
    """)
    await conn.close()
    
    print(f"Fetched {len(rows)} active TLE records from PostgreSQL DB.")
    
    # Benchmark pure vectorized SGP4 propagation
    t0 = time.perf_counter()
    results = propagate_positions_vectorized(rows)
    dt = time.perf_counter() - t0
    
    print(f"Propagated {len(results)} positions via SatrecArray vectorization in {dt:.4f}s ({dt*1000:.1f}ms).")

if __name__ == "__main__":
    asyncio.run(main())
