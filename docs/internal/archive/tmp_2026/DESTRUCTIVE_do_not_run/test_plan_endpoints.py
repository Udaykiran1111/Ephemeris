"""
Comprehensive Verification Script for Plan Pillar API Endpoints & DB Persistence.
"""
import asyncio
import asyncpg
from datetime import datetime, timezone
from backend.db import get_pool
from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory
from backend.plan.conjunction import evaluate_launch_conjunctions
from backend.plan.window_scorer import rank_launch_windows

DB_URL = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    print("=========================================================================")
    print("       EPHEMERIS LCOLA PLAN PILLAR END-TO-END VERIFICATION TEST           ")
    print("=========================================================================\n")

    conn = await asyncpg.connect(DB_URL)
    
    req = LaunchPlanRequest(
        name="Falcon9 Starlink Group 8-1 Launch",
        launch_site_lat=28.56,
        launch_site_lon=-80.57,
        target_apogee_km=300.0,
        target_perigee_km=200.0,
        target_inclination_deg=53.2,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime.now(timezone.utc),
    )

    # 1. Trajectory Simulation Test
    print("--- 1. Testing Trajectory Builder ---")
    timeline = build_trajectory(req)
    print(f"Plan Name:    {timeline.plan_name}")
    print(f"Points Count: {len(timeline.points)}")
    print(f"Final Alt:    {timeline.final_alt_km:.2f} km")
    print(f"Final Vel:    {timeline.final_vel_kms:.3f} km/s")
    assert len(timeline.points) > 400
    assert 150.0 <= timeline.final_alt_km <= 400.0
    assert 7.4 <= timeline.final_vel_kms <= 8.6
    print("-> Trajectory Builder PASS!\n")

    # 2. Launch Conjunction Engine & Fuse Cross-link Test
    print("--- 2. Testing Launch Conjunction Engine & Fuse Escalation ---")
    report = await evaluate_launch_conjunctions(conn, timeline, threshold_km=50.0)
    print(f"Objects Scanned:    {report.total_objects_scanned}")
    print(f"Conjunctions Found: {report.conjunctions_found}")
    for m in report.matches[:3]:
        print(f"  - [{m.risk_level.upper()}] {m.entity_name} (NORAD {m.norad_id}) | Miss: {m.miss_distance_km:.2f} km | Fuse Escalated: {m.fuse_case_escalated}")
    assert report.total_objects_scanned > 0
    print("-> Launch Conjunction Engine PASS!\n")

    # 3. Launch Window Scorer Test
    print("--- 3. Testing Launch Window Scorer (Parallelized) ---")
    window_resp = await rank_launch_windows(conn, req, window_hours=4.0, step_minutes=30)
    print(f"Ranked Windows Count: {len(window_resp.ranked_windows)}")
    best_w = window_resp.ranked_windows[0]
    print(f"Best Window Liftoff:  {best_w.candidate_launch_time} | Risk Score: {best_w.risk_score} | Conjunctions: {best_w.num_conjunctions}")
    assert len(window_resp.ranked_windows) >= 8
    print("-> Launch Window Scorer PASS!\n")

    # 4. Database Persistence Test
    print("--- 4. Testing PostgreSQL Persistence ---")
    async with conn.transaction():
        plan_id = await conn.fetchval(
            """
            INSERT INTO launch_plans (name, launch_site_lat, launch_site_lon, target_apogee_km, target_perigee_km, target_inclination_deg, vehicle_class, candidate_launch_time)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING id
            """,
            req.name, req.launch_site_lat, req.launch_site_lon, req.target_apogee_km, req.target_perigee_km, req.target_inclination_deg, req.vehicle_class, req.candidate_launch_time
        )
        for match in report.matches:
            dt_match = datetime.fromisoformat(match.trajectory_timestamp)
            await conn.execute(
                """
                INSERT INTO launch_conjunctions (launch_plan_id, candidate_launch_time, trajectory_timestamp, norad_id, miss_distance_km, relative_velocity_km_s, risk_level)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                plan_id, req.candidate_launch_time, dt_match, match.norad_id, match.miss_distance_km, match.relative_velocity_km_s, match.risk_level
            )

    saved_plan = await conn.fetchrow("SELECT * FROM launch_plans WHERE id = $1", plan_id)
    saved_conjs = await conn.fetch("SELECT * FROM launch_conjunctions WHERE launch_plan_id = $1", plan_id)
    print(f"Saved Plan ID:          {saved_plan['id']}")
    print(f"Saved Conjunction Rows: {len(saved_conjs)}")
    assert saved_plan is not None
    assert len(saved_conjs) == len(report.matches)
    print("-> PostgreSQL Persistence PASS!\n")

    await conn.close()
    print("=========================================================================")
    print("       ALL PLAN PILLAR VERIFICATION TESTS COMPLETED SUCCESSFULLY!        ")
    print("=========================================================================")

if __name__ == "__main__":
    asyncio.run(main())
