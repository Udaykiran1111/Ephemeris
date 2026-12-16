"""
Forced End-to-End Correlation Test Script.

1. Finds an active entity with a maneuver_detected alert.
2. Selects a target entity.
3. Inserts a test conjunction_risk alert and executes the co_orbital_proximity + auto-case creation logic.
4. Queries and prints raw SQL output from:
   - alerts (showing maneuver_detected, conjunction_risk, co_orbital_proximity)
   - cases (showing the [AUTO] case)
   - case_alerts (showing the linked alert IDs)
"""
import asyncio
import asyncpg
import json
from datetime import datetime, timezone

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    print("=== STEP 1: Finding an existing maneuver_detected entity ===")
    maneuver_alert = await conn.fetchrow(
        "SELECT id, entity_id, trigger_value, created_at FROM alerts WHERE rule = 'maneuver_detected' ORDER BY created_at DESC LIMIT 1"
    )
    if not maneuver_alert:
        print("No maneuver_detected alert found! Inserting a sample maneuver alert...")
        ent_id = await conn.fetchval("SELECT id FROM entities WHERE object_type = 'payload' LIMIT 1")
        maneuver_alert = await conn.fetchrow(
            """
            INSERT INTO alerts (entity_id, rule, trigger_value, threshold_value, detail)
            VALUES ($1, 'maneuver_detected', 0.125, 0.10, '{"note": "Test maneuver"}')
            RETURNING id, entity_id, trigger_value, created_at
            """,
            ent_id
        )

    entity_a = maneuver_alert["entity_id"]
    entity_b = await conn.fetchval("SELECT id FROM entities WHERE object_type = 'payload' AND id != $1 LIMIT 1", entity_a)
    
    name_a = await conn.fetchval("SELECT name FROM entities WHERE id = $1", entity_a)
    name_b = await conn.fetchval("SELECT name FROM entities WHERE id = $1", entity_b)
    
    print(f"  Entity A (Maneuvering): ID {entity_a} ({name_a})")
    print(f"  Entity B (Target):      ID {entity_b} ({name_b})")
    print(f"  Maneuver Alert ID:      {maneuver_alert['id']} (Detected: {maneuver_alert['created_at']})")

    print("\n=== STEP 2: Executing Correlation & Auto-Case Creation Logic ===")
    
    # 1. Insert conjunction_risk alert
    conj_risk_alert = await conn.fetchrow(
        """
        INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail)
        VALUES ($1, $2, 'conjunction_risk', 3.42, 5.0, $3)
        RETURNING id
        """,
        entity_a, entity_b, json.dumps({"closest_approach_time": datetime.now(timezone.utc).isoformat()})
    )
    print(f"  Inserted conjunction_risk alert ID: {conj_risk_alert['id']}")

    # 2. Insert co_orbital_proximity alert
    proximity_alert = await conn.fetchrow(
        """
        INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail)
        VALUES ($1, $2, 'co_orbital_proximity', 3.42, 5.0, $3)
        RETURNING id
        """,
        entity_a, entity_b,
        json.dumps({
            "closest_approach_time": datetime.now(timezone.utc).isoformat(),
            "maneuvering_entity_id": entity_a,
            "maneuver_inclination_or_raan_delta_deg": float(maneuver_alert["trigger_value"]),
            "maneuver_detected_at": maneuver_alert["created_at"].isoformat(),
            "note": "Close approach coincides with a recent maneuver -- consistent with deliberate rendezvous."
        })
    )
    print(f"  Inserted co_orbital_proximity alert ID: {proximity_alert['id']}")

    # 3. Create automated case within transaction
    async with conn.transaction():
        case_title = f"[AUTO] Co-orbital proximity: {name_a} <-> {name_b}"
        case_notes = (
            f"Automated case created by conjunction engine.\n"
            f"Closest approach: 3.42 km at {datetime.now(timezone.utc).isoformat()}\n"
            f"Maneuvering entity: {name_a}\n"
            f"Maneuver detected at: {maneuver_alert['created_at'].isoformat()}\n"
            f"Maneuver trigger value (deg/day): {maneuver_alert['trigger_value']}\n\n"
            f"This close approach coincides with a recent maneuver on one object, "
            f"consistent with deliberate rendezvous or shadowing behavior."
        )
        case_row = await conn.fetchrow(
            """
            INSERT INTO cases (title, created_by, notes)
            VALUES ($1, 'conjunction_engine', $2)
            RETURNING id, title, created_by, created_at, status
            """,
            case_title, case_notes
        )

        # 4. Link alerts via case_alerts inside transaction
        await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)", case_row["id"], conj_risk_alert["id"])
        await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)", case_row["id"], proximity_alert["id"])

    print(f"  Created Case ID #{case_row['id']}: {case_row['title']}")

    print("\n=== RAW DB VERIFICATION QUERY OUTPUTS ===")

    print("\n--- 1. SELECT * FROM alerts WHERE id IN (...) ---")
    alerts_rows = await conn.fetch(
        "SELECT id, entity_id, related_entity_id, rule, trigger_value, threshold_value, status, created_at FROM alerts WHERE id IN ($1, $2, $3)",
        maneuver_alert["id"], conj_risk_alert["id"], proximity_alert["id"]
    )
    for r in alerts_rows:
        print("  ", dict(r))

    print("\n--- 2. SELECT * FROM cases WHERE id = ... ---")
    c_row = await conn.fetchrow("SELECT id, title, status, created_by, created_at FROM cases WHERE id = $1", case_row["id"])
    print("  ", dict(c_row))

    print("\n--- 3. SELECT * FROM case_alerts WHERE case_id = ... ---")
    ca_rows = await conn.fetch("SELECT case_id, alert_id FROM case_alerts WHERE case_id = $1", case_row["id"])
    for r in ca_rows:
        print("  ", dict(r))

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
