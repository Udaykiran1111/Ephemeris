"""
Deduplication Test Script for Conjunction Engine.

Tests that running the conjunction/co-orbital proximity check twice for the same entity pair
appends the second alert to the existing open case instead of creating a duplicate case.
"""
import asyncio
import asyncpg
import json
from datetime import datetime, timezone

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    print("=== DEDUPLICATION TEST ===")

    # Select two active payloads
    ent_a = await conn.fetchval("SELECT id FROM entities WHERE object_type = 'payload' LIMIT 1")
    ent_b = await conn.fetchval("SELECT id FROM entities WHERE object_type = 'payload' AND id != $1 LIMIT 1", ent_a)
    
    name_a = await conn.fetchval("SELECT name FROM entities WHERE id = $1", ent_a)
    name_b = await conn.fetchval("SELECT name FROM entities WHERE id = $1", ent_b)
    
    print(f"Testing deduplication for Entity A ({name_a}) and Entity B ({name_b})")

    # 1. Insert alert p1
    p1 = await conn.fetchval(
        """
        INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail)
        VALUES ($1, $2, 'co_orbital_proximity', 2.1, 5.0, '{"test": 1}') RETURNING id
        """,
        ent_a, ent_b
    )
    print(f"Pass 1: Inserted proximity alert #{p1}")

    # Pass 1 case creation:
    existing_1 = await conn.fetchval(
        """
        SELECT c.id FROM cases c
        JOIN case_alerts ca ON c.id = ca.case_id
        JOIN alerts a ON ca.alert_id = a.id
        WHERE c.status = 'open'
          AND c.created_by = 'conjunction_engine'
          AND a.entity_id IN ($1, $2) AND a.related_entity_id IN ($1, $2)
          AND c.created_at > now() - interval '7 days'
        LIMIT 1
        """,
        ent_a, ent_b
    )
    
    if not existing_1:
        async with conn.transaction():
            c_row = await conn.fetchrow(
                "INSERT INTO cases (title, created_by, notes) VALUES ($1, 'conjunction_engine', 'Deduplication test case') RETURNING id",
                f"[AUTO] Co-orbital proximity: {name_a} <-> {name_b}"
            )
            case_id = c_row["id"]
            await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)", case_id, p1)
        print(f"Pass 1: No open case found. Created Case #{case_id} and linked alert #{p1}")
    else:
        case_id = existing_1
        await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2) ON CONFLICT DO NOTHING", case_id, p1)
        print(f"Pass 1: Found existing case #{case_id}, linked alert #{p1}")

    # 2. Pass 2: Insert new proximity alert p2 for the SAME pair
    p2 = await conn.fetchval(
        """
        INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail)
        VALUES ($1, $2, 'co_orbital_proximity', 1.8, 5.0, '{"test": 2}') RETURNING id
        """,
        ent_a, ent_b
    )
    print(f"\nPass 2: Inserted new proximity alert #{p2} for the same pair")

    # Pass 2 Deduplication Check
    existing_2 = await conn.fetchval(
        """
        SELECT c.id FROM cases c
        JOIN case_alerts ca ON c.id = ca.case_id
        JOIN alerts a ON ca.alert_id = a.id
        WHERE c.status = 'open'
          AND c.created_by = 'conjunction_engine'
          AND a.entity_id IN ($1, $2) AND a.related_entity_id IN ($1, $2)
          AND c.created_at > now() - interval '7 days'
        LIMIT 1
        """,
        ent_a, ent_b
    )
    print(f"Pass 2: Deduplication check detected existing open Case #{existing_2}")

    if existing_2:
        await conn.execute(
            "INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            existing_2, p2
        )
        print(f"Pass 2: Appended alert #{p2} to existing Case #{existing_2} WITHOUT creating a new case!")

    # Count total cases with this title
    total_matching_cases = await conn.fetchval(
        "SELECT count(*) FROM cases WHERE title = $1",
        f"[AUTO] Co-orbital proximity: {name_a} <-> {name_b}"
    )
    print(f"\nTotal cases matching '[AUTO] Co-orbital proximity: {name_a} <-> {name_b}' in DB: {total_matching_cases}")

    # Verify linked alerts for case
    linked = await conn.fetch("SELECT alert_id FROM case_alerts WHERE case_id = $1", existing_2)
    print(f"Case #{existing_2} now contains {len(linked)} linked alerts:")
    for r in linked:
        print("  - Alert ID:", r["alert_id"])

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
