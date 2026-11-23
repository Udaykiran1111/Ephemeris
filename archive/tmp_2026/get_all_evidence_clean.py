import asyncio
import os
import sys
import asyncpg

async def main():
    print("Connecting to database...")
    try:
        conn = await asyncpg.connect("postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris", timeout=4)
    except Exception:
        conn = await asyncpg.connect("postgresql://ephemeris:ephemeris@localhost:5435/ephemeris", timeout=4)

    lines = []
    lines.append("============================================================")
    lines.append("EPHEMERIS — REMEDIATION BRIEF PART 5 VERIFIED EVIDENCE REPORT")
    lines.append("============================================================\n")

    # Item 2: SELECT object_type, COUNT(*) FROM entities GROUP BY object_type
    lines.append("--- (2) DIRECT DB QUERY: object_type COUNTS ---")
    lines.append("SQL: SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY count DESC;\n")
    counts = await conn.fetch("SELECT object_type, COUNT(*) AS cnt FROM entities GROUP BY object_type ORDER BY cnt DESC")
    lines.append("object_type | count")
    lines.append("------------+-------")
    for r in counts:
        lines.append(f"{r['object_type']:<11} | {r['cnt']:,}")
    lines.append("\n")

    # Item 3: Day-bucketed gap query for orbit_decay_anomaly
    lines.append("--- (3) DIRECT DB QUERY: DAY-BUCKETED DECAY ALERTS ---")
    lines.append("SQL: SELECT date_trunc('day', created_at) AS day, COUNT(*) FROM alerts WHERE rule = 'orbit_decay_anomaly' GROUP BY day ORDER BY day;\n")
    day_counts = await conn.fetch("SELECT date_trunc('day', created_at) AS day, COUNT(*) AS cnt FROM alerts WHERE rule = 'orbit_decay_anomaly' GROUP BY day ORDER BY day")
    lines.append("day                    | count")
    lines.append("-----------------------+-------")
    for r in day_counts:
        lines.append(f"{r['day'].strftime('%Y-%m-%d %H:%M:%S')} | {r['cnt']}")
    lines.append("\n")

    report_str = "\n".join(lines)
    print(report_str)
    
    with open("tmp/final_evidence_report.txt", "w", encoding="utf-8") as f:
        f.write(report_str)
        f.flush()
        os.fsync(f.fileno())

    await conn.close()
    sys.exit(0)

if __name__ == "__main__":
    asyncio.run(main())
