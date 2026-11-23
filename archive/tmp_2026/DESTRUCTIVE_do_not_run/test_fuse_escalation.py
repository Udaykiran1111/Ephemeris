import sys
sys.path.insert(0, ".")
import asyncio
from datetime import datetime, timezone, timedelta
import numpy as np

from backend.db import init_pool, close_pool
from backend.plan.models import TrajectoryTimeline, TrajectoryPoint
from backend.plan.conjunction import evaluate_launch_conjunctions, fetch_catalog_tles
from backend.propagation import propagate_position

async def run_fuse_test():
    pool = await init_pool()
    async with pool.acquire() as conn:
        print("=== FUSE ESCALATION & DEDUPLICATION TEST ===")
        
        # 1. Fetch catalog and pick a target entity
        catalog = await fetch_catalog_tles(conn)
        target_rec = catalog[0]
        entity_id = target_rec["entity_id"]
        norad_id = target_rec["norad_id"]
        entity_name = target_rec["name"]
        
        print(f"Target Entity: #{norad_id} ({entity_name}), entity_id={entity_id}")
        
        now_utc = datetime.now(timezone.utc)
        cols = await conn.fetch("SELECT column_name FROM information_schema.columns WHERE table_name = 'alerts'")
        print("Alerts columns:", [c["column_name"] for c in cols])
        
        import json
        alert_id = await conn.fetchval("""
            INSERT INTO alerts (entity_id, rule, detail, created_at)
            VALUES ($1, 'maneuver_detected', $2::json, $3)
            RETURNING id
        """, entity_id, json.dumps({"description": "Detected along-track maneuver"}), now_utc - timedelta(days=2))
        print(f"Inserted synthetic maneuver_detected alert ID: {alert_id}")
        
        # 3. Propagate target entity to now to get exact ECI position
        pos_res = propagate_position(target_rec["line1"], target_rec["line2"], at_time=now_utc)
        sat_pos = np.array(pos_res["position_km"])
        sat_vel = np.array(pos_res["velocity_km_s"])
        
        # Create synthetic trajectory point offset by 8.0 km (Medium/High Risk: 8.0 km < 15.0 km threshold)
        synth_pos = sat_pos + np.array([8.0, 0.0, 0.0])
        synth_vel = sat_vel + np.array([0.1, 0.0, 0.0])
        
        timeline = TrajectoryTimeline(
            plan_name="Synthetic Fuse Verification Plan",
            vehicle_class="falcon9_leo",
            liftoff_time=now_utc.isoformat(),
            duration_sec=10.0,
            final_alt_km=200.0,
            final_vel_kms=7.8,
            achievable_perigee_km=154.0,
            achievable_apogee_km=836.0,
            points=[
                TrajectoryPoint(
                    t_sec=0.0,
                    timestamp=now_utc.isoformat(),
                    alt_km=200.0,
                    pos_eci=synth_pos.tolist(),
                    vel_eci=synth_vel.tolist()
                )
            ]
        )
        
        # Clean up any pre-existing case for this exact title
        expected_title = f"[PLAN-FUSE] Launch Conflict: Synthetic Fuse Verification Plan vs {entity_name} ({norad_id})"
        await conn.execute("DELETE FROM cases WHERE title = $1", expected_title)
        
        # 4. FIRST RUN: Trigger Conjunction Check
        print("\n--- FIRST RUN: Triggering Conjunction Check ---")
        report1 = await evaluate_launch_conjunctions(
            conn=conn,
            timeline=timeline,
            catalog=[target_rec],
            threshold_km=50.0,
            sample_interval_sec=1
        )
        
        print(f"Matches Found: {len(report1.matches)}")
        for m in report1.matches:
            print(f"  Match: NORAD {m.norad_id} | Miss: {m.miss_distance_km:.2f} km | Precedent Alerts: {m.precedent_anomaly_count} | Fuse Escalated: {m.fuse_case_escalated}")
            
        case_row1 = await conn.fetchrow("SELECT id, title, status, created_by, created_at, notes FROM cases WHERE title = $1", expected_title)
        print(f"\n[CASE CREATED IN DATABASE]:")
        print(f"  ID: {case_row1['id']}")
        print(f"  Title: {case_row1['title']}")
        print(f"  Status: {case_row1['status']}")
        print(f"  Created By: {case_row1['created_by']}")
        print(f"  Notes: {case_row1['notes']}\n")
        
        # 5. SECOND RUN (Repeat): Verify Deduplication
        print("--- SECOND RUN (REPEAT): Checking Deduplication ---")
        report2 = await evaluate_launch_conjunctions(
            conn=conn,
            timeline=timeline,
            catalog=[target_rec],
            threshold_km=50.0,
            sample_interval_sec=1
        )
        
        cases_count = await conn.fetchval("SELECT COUNT(*) FROM cases WHERE title = $1", expected_title)
        print(f"Total Cases Count in Database for Title: {cases_count}")
        if cases_count == 1:
            print(">>> DEDUPLICATION VERIFIED: Repeat run did NOT create a duplicate case!")
            
        # Clean up test alert & test case
        await conn.execute("DELETE FROM alerts WHERE id = $1", alert_id)
        await conn.execute("DELETE FROM cases WHERE title = $1", expected_title)
        
    await close_pool()

if __name__ == "__main__":
    asyncio.run(run_fuse_test())
