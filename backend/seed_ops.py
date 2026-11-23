import datetime
import json
import os
from typing import Any

try:
    import asyncpg
except ImportError:
    asyncpg = None

async def prune_and_seed_db(conn: Any):
    seed_demo = os.environ.get("SEED_DEMO_DATA", "false").lower() == "true"
    if not seed_demo:
        # No side effects at all when demo seeding is off (previously this
        # deleted a local file at every API start).
        print("[seed_ops] SEED_DEMO_DATA=false; skipping operational pruning/seeding and keeping database state.")
        return

    print("[seed_ops] Database pruning and seeding is enabled (SEED_DEMO_DATA=true).")

    # 1. Purge ONLY previously seeded demo alerts/cases. Real alerts of the same
    #    rule and real analyst cases without linked alerts are never touched.
    alerts = await conn.fetch(
        """
        SELECT id, rule FROM alerts
        WHERE rule IN ('conjunction_risk', 'maneuver_detected')
          AND (detail->>'is_demo_data')::boolean IS TRUE
        """
    )
    alert_ids = [a["id"] for a in alerts]

    deleted_alerts_log = [dict(a) for a in alerts]
    deleted_cases_log = []

    if alert_ids:
        # Delete alerts
        await conn.execute("DELETE FROM alerts WHERE id = ANY($1)", alert_ids)

        # Find demo cases that have no links left in case_alerts
        empty_cases = await conn.fetch(
            """
            SELECT id, title, created_at FROM cases c
            WHERE c.title LIKE '[DEMO DATA]%'
              AND NOT EXISTS (
                SELECT 1 FROM case_alerts ca WHERE ca.case_id = c.id
            )
            """
        )
        deleted_cases_log = [dict(c) for c in empty_cases]
        empty_case_ids = [c["id"] for c in empty_cases]
        if empty_case_ids:
            await conn.execute("DELETE FROM cases WHERE id = ANY($1)", empty_case_ids)

    # Write the logs of what we deleted right now (logs/, gitignored)
    log_dir = os.getenv("EPHEMERIS_LOG_DIR", "logs")
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, "delete_result.txt"), "w") as f:
        f.write(json.dumps({
            "status": "success",
            "deleted_alerts": deleted_alerts_log,
            "deleted_cases": deleted_cases_log
        }, indent=2, default=str))
        
    print(f"[seed_ops] Purged {len(deleted_alerts_log)} fabricated alerts and {len(deleted_cases_log)} empty cases.")

    # 2. Seed mock alerts and cases ONLY if SEED_DEMO_DATA is 'true'
    seed_demo = os.environ.get("SEED_DEMO_DATA", "false").lower() == "true"
    if seed_demo:
        case_count = await conn.fetchval("SELECT count(*) FROM cases")
        if case_count == 0:
            print("[seed_ops] SEED_DEMO_DATA=true: Seeding mock operational cases & alerts...")
            # Find ISS and some Starlink entities in DB to link alerts to
            iss = await conn.fetchrow("SELECT id, name FROM entities WHERE name ILIKE '%ISS (ZARYA)%' LIMIT 1")
            starlink = await conn.fetchrow("SELECT id, name FROM entities WHERE name ILIKE '%STARLINK%' LIMIT 1")
            debris = await conn.fetchrow("SELECT id, name FROM entities WHERE object_type = 'debris' LIMIT 1")
            
            now = datetime.datetime.now(datetime.timezone.utc)
            
            # Fallback IDs if they are not in the DB
            iss_id = iss["id"] if iss else None
            starlink_id = starlink["id"] if starlink else None
            debris_id = debris["id"] if debris else None
            
            # Insert general alerts with demo/mock indicator
            alert_ids = []
            if iss_id and debris_id:
                alert1 = await conn.fetchrow(
                    """
                    INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail, status, created_at)
                    VALUES ($1, $2, 'conjunction_risk', 0.85, 2.5, $3, 'open', $4)
                    RETURNING id
                    """,
                    iss_id, debris_id,
                    json.dumps({
                        "predicted_miss_distance_km": 1.12, 
                        "relative_velocity_km_s": 14.2, 
                        "conjunction_epoch": (now + datetime.timedelta(hours=2)).isoformat(),
                        "is_demo_data": True
                    }),
                    now - datetime.timedelta(minutes=15)
                )
                alert_ids.append(alert1["id"])
                
            if starlink_id:
                alert2 = await conn.fetchrow(
                    """
                    INSERT INTO alerts (entity_id, rule, trigger_value, threshold_value, detail, status, created_at)
                    VALUES ($1, 'maneuver_detected', 15.4, 2.0, $2, 'open', $3)
                    RETURNING id
                    """,
                    starlink_id,
                    json.dumps({
                        "altitude_change_km": 15.4, 
                        "timeframe_hours": 12, 
                        "maneuver_type": "prograde_boost",
                        "is_demo_data": True
                    }),
                    now - datetime.timedelta(hours=2)
                )
                alert_ids.append(alert2["id"])
                
            # Create cases with [DEMO] visual flag in UI/title
            case1_notes = "ALERT HIGHLIGHT: Close approach predicted between ISS Zarya and debris fragment. Debris size categorized as Medium. Monitor collision probability and plan evasive boost maneuver if miss distance decreases below 1.0 km."
            case1 = await conn.fetchrow(
                """
                INSERT INTO cases (title, status, created_by, notes, created_at, updated_at)
                VALUES ('[DEMO DATA] Cosmos 1408 Fragment Conjunction Watch with ISS', 'under_review', 'analyst_guest', $1, $2, $2)
                RETURNING id
                """,
                case1_notes, now - datetime.timedelta(minutes=10)
            )
            
            case2_notes = "ALERT HIGHLIGHT: Automated detection of active maneuver on Starlink payload. Orbit raised to mitigate orbital decay or evade local space debris cloud. Non-ballistic drift confirmed."
            case2 = await conn.fetchrow(
                """
                INSERT INTO cases (title, status, created_by, notes, created_at, updated_at)
                VALUES ('[DEMO DATA] Maneuver Detected Starlink Payload', 'open', 'analyst_guest', $1, $2, $2)
                RETURNING id
                """,
                case2_notes, now - datetime.timedelta(hours=1)
            )
            
            # Link cases to alerts
            if alerts_linked := alert_ids:
                if len(alerts_linked) >= 1:
                    await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)", case1["id"], alerts_linked[0])
                if len(alerts_linked) >= 2:
                    await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)", case2["id"], alerts_linked[1])
                    
            print(f"[seed_ops] Operations seeding complete. Seeded 2 cases linked to alerts.")
    else:
        print("[seed_ops] SEED_DEMO_DATA=false; skipping operational seeding and keeping empty state.")
