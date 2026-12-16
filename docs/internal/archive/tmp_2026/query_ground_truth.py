import asyncio
import asyncpg

async def main():
    conn = await asyncpg.connect('postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris')
    out = []

    # 1. STARLINK-35202 (NORAD 65647) exact perigee values
    out.append("=== ITEM 1: STARLINK-35202 (NORAD 65647) TLE HISTORY ===")
    starlink_tles = await conn.fetch("""
        SELECT th.epoch, th.perigee_km, th.apogee_km, th.inclination_deg
        FROM tle_history th
        JOIN entities e ON e.id = th.entity_id
        WHERE e.norad_id = 65647
        ORDER BY th.epoch DESC LIMIT 10;
    """)
    for r in starlink_tles:
        out.append(f"Epoch: {r['epoch']} | Perigee: {r['perigee_km']:.2f} km | Apogee: {r['apogee_km']:.2f} km | Inc: {r['inclination_deg']:.2f} deg")

    # 2. Alerts count with current vs prior 24h window
    out.append("\n=== ITEM 2: ALERTS BY HOUR (TIMELINE) ===")
    timeline = await conn.fetch("""
        SELECT date_trunc('hour', created_at) AS h_time, rule, count(*) as cnt
        FROM alerts
        GROUP BY h_time, rule
        ORDER BY h_time DESC;
    """)
    for r in timeline:
        out.append(f"Hour: {r['h_time']} | Rule: {r['rule']} | Count: {r['cnt']}")

    # Check alert totals in current 24h vs prior 24h
    current_raw = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at > now() - interval '24 hours';")
    prior_raw = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at > now() - interval '48 hours' AND created_at <= now() - interval '24 hours';")
    older_raw = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at <= now() - interval '48 hours';")
    out.append(f"\nRaw Alert Counts -> Current 24h: {current_raw} | Prior 24h: {prior_raw} | Older than 48h: {older_raw}")

    # 3. Entity stats breakdown
    out.append("\n=== ITEM 3: ENTITY OBJECT_TYPE COUNTS ===")
    ent_counts = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    for r in ent_counts:
        out.append(f"Object Type: {r['object_type']} | Count: {r['count']}")

    await conn.close()
    
    res = "\n".join(out)
    with open('d:/Downloads/ephemeris1/tmp/ground_truth_output.txt', 'w') as f:
        f.write(res)
    print("Ground truth query complete! Output written to tmp/ground_truth_output.txt")

if __name__ == '__main__':
    asyncio.run(main())
