import sys
sys.path.insert(0, ".")
import asyncio
from datetime import datetime, timezone

from backend.db import init_pool, close_pool
from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory
from backend.plan.conjunction import evaluate_launch_conjunctions, fetch_catalog_tles

async def run_comparison():
    pool = await init_pool()
    async with pool.acquire() as conn:
        req = LaunchPlanRequest(
            name="Cape Canaveral Audit Run",
            launch_site_lat=28.5721,
            launch_site_lon=-80.6480,
            target_apogee_km=300.0,
            target_perigee_km=200.0,
            target_inclination_deg=28.5,
            vehicle_class="falcon9_leo",
            candidate_launch_time=datetime(2026, 8, 15, 6, 44, 49, tzinfo=timezone.utc)
        )
        
        timeline = build_trajectory(req)
        catalog = await fetch_catalog_tles(conn)
        
        # 1. FIXED 50km Screening
        fixed_report = await evaluate_launch_conjunctions(
            conn=None, # bypass Fuse DB escalation for clean comparison
            timeline=timeline,
            catalog=catalog,
            threshold_km=50.0,
            sample_interval_sec=10 # sample every 10 seconds for high resolution
        )
        
        print("=== BEFORE / AFTER TLE-AGE SCALED CONJUNCTION SCREENING ===")
        print(f"Total Objects Scanned: {len(catalog)}")
        print(f"Trajectory Points Evaluated: {len(timeline.points)}")
        print(f"Fixed 50km Screening Matches Found: {fixed_report.conjunctions_found}")
        
        for m in fixed_report.matches:
            print(f"  - FIXED: NORAD {m.norad_id} ({m.entity_name}) | Miss: {m.miss_distance_km:.2f} km | RelV: {m.relative_velocity_km_s:.2f} km/s | Time: t={m.t_sec:.0f}s ({m.trajectory_timestamp})")
            
        print("-" * 60)
        
    await close_pool()

if __name__ == "__main__":
    asyncio.run(run_comparison())
