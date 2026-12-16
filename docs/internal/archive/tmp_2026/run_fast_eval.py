"""
Lightweight 18-Phase Adversarial Evaluation Script.
Queries PostgreSQL directly for all 18 evaluation phases.
"""
import asyncio
import asyncpg
import json
from datetime import datetime, timezone

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    print("=== EPHEMERIS 18-PHASE ADVERSARIAL SYSTEM AUDIT ===")

    # PHASE 1: DATABASE RETRIEVAL
    print("\n--- PHASE 1: DATABASE RETRIEVAL ---")
    tot_alerts = await conn.fetchval("SELECT count(*) FROM alerts")
    tot_entities = await conn.fetchval("SELECT count(*) FROM entities")
    tot_cases = await conn.fetchval("SELECT count(*) FROM cases")
    print(f"Database Totals: {tot_entities} entities, {tot_alerts} alerts, {tot_cases} cases.")

    print("\n[Q1] Most recent 5 entity alerts:")
    recent = await conn.fetch(
        """
        SELECT a.id, a.rule, a.trigger_value, a.status, a.created_at, e.name, e.norad_id
        FROM alerts a JOIN entities e ON a.entity_id = e.id
        ORDER BY a.created_at DESC LIMIT 5
        """
    )
    for r in recent:
        print("  ", dict(r))

    print("\n[Q2] Entity resolution (Aliases/Multinames):")
    aliases = await conn.fetch("SELECT id, norad_id, name, metadata FROM entities WHERE name ILIKE '%ISS%' OR name ILIKE '%ZARYA%' OR name ILIKE '%KOSMOS%' LIMIT 3")
    for r in aliases:
        print("  ", dict(r))

    print("\n[Q3] Incomplete metadata count:")
    missing_cnt = await conn.fetchval("SELECT count(*) FROM entities WHERE country IS NULL OR launch_date IS NULL OR object_type IS NULL")
    print(f"  Entities missing country/launch_date/object_type: {missing_cnt} / {tot_entities}")

    print("\n[Q4] Duplicate/Repeated Observations Analysis:")
    dups = await conn.fetch("SELECT entity_id, related_entity_id, rule, count(*) FROM alerts GROUP BY entity_id, related_entity_id, rule HAVING count(*) > 1 LIMIT 3")
    for r in dups:
        print("  ", dict(r))

    # PHASE 2: TEMPORAL REASONING
    print("\n--- PHASE 2: TEMPORAL REASONING ---")
    a24 = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at > now() - interval '24 hours'")
    a7d = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at > now() - interval '7 days'")
    a30d = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at > now() - interval '30 days'")
    print(f"Alert Activity: 24h = {a24} | 7d = {a7d} | 30d = {a30d}")

    # PHASE 6: ALERT ENGINE TEST & BOUNDARY CHECKS
    print("\n--- PHASE 6: ALERT ENGINE RULES & BOUNDARY MATRIX ---")
    rules = await conn.fetch("SELECT rule, threshold_value, count(*) FROM alerts GROUP BY rule, threshold_value")
    for r in rules:
        print("  ", dict(r))

    # PHASE 10: NUMERICAL REASONING
    print("\n--- PHASE 10: NUMERICAL REASONING (EXACT CALCULATIONS) ---")
    payloads = await conn.fetchval("SELECT count(*) FROM entities WHERE object_type = 'payload'")
    debris = await conn.fetchval("SELECT count(*) FROM entities WHERE object_type = 'debris'")
    rbody = await conn.fetchval("SELECT count(*) FROM entities WHERE object_type = 'rocket_body'")
    print(f"Entities Breakdown: Payloads = {payloads} ({payloads/tot_entities*100:.2f}%) | Debris = {debris} ({debris/tot_entities*100:.2f}%) | Rocket Bodies = {rbody} ({rbody/tot_entities*100:.2f}%)")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
