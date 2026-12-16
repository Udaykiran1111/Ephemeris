"""
Diagnostic script to check current database name, server port, and existing rows for alerts #396846, #396847, case #7 without mutating state.
"""
import asyncio
import asyncpg

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    
    # 1. Connection info
    row = await conn.fetchrow("SELECT current_database(), inet_server_port(), inet_client_addr(), inet_client_port()")
    print("=== CONNECTION INFO ===")
    print("  Database:", row["current_database"])
    print("  Server Port:", row["inet_server_port"])
    print("  Client Addr:", row["inet_client_addr"])
    print("  Client Port:", row["inet_client_port"])
    
    # 2. Check alert IDs 396846, 396847
    print("\n=== ALERT CHECK (396846, 396847) ===")
    alerts = await conn.fetch("SELECT id, rule, created_at FROM alerts WHERE id IN (396846, 396847)")
    print(f"  Found {len(alerts)} alerts:")
    for a in alerts:
        print("   ", dict(a))
        
    # 3. Check co_orbital_proximity alerts overall
    print("\n=== ALL CO_ORBITAL_PROXIMITY ALERTS ===")
    cop = await conn.fetch("SELECT id, entity_id, related_entity_id, rule, created_at FROM alerts WHERE rule = 'co_orbital_proximity'")
    print(f"  Total co_orbital_proximity alerts in DB: {len(cop)}")
    for a in cop:
        print("   ", dict(a))

    # 4. Check case #7 and [AUTO] cases overall
    print("\n=== CASES CHECK ===")
    case7 = await conn.fetchrow("SELECT id, title, created_by, created_at FROM cases WHERE id = 7")
    print("  Case #7:", dict(case7) if case7 else "NOT FOUND")
    
    auto_cases = await conn.fetch("SELECT id, title, created_by, created_at FROM cases WHERE title LIKE '[AUTO]%' OR created_by = 'conjunction_engine'")
    print(f"  Total [AUTO] / conjunction cases in DB: {len(auto_cases)}")
    for c in auto_cases:
        d = dict(c)
        d['title'] = str(d['title']).encode('ascii', 'replace').decode('ascii')
        print("   ", d)

    # 5. Check case_alerts
    print("\n=== CASE_ALERTS CHECK FOR CASE 7 ===")
    ca = await conn.fetch("SELECT case_id, alert_id FROM case_alerts WHERE case_id = 7")
    print(f"  case_alerts rows for case 7: {len(ca)}")
    for r in ca:
        print("   ", dict(r))

    # 6. Check total rows in alerts and cases
    total_alerts = await conn.fetchval("SELECT count(*) FROM alerts")
    total_cases = await conn.fetchval("SELECT count(*) FROM cases")
    max_alert_id = await conn.fetchval("SELECT max(id) FROM alerts")
    max_case_id = await conn.fetchval("SELECT max(id) FROM cases")
    print(f"\n=== DB STATS ===")
    print(f"  Total alerts: {total_alerts} (max ID: {max_alert_id})")
    print(f"  Total cases:  {total_cases} (max ID: {max_case_id})")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
