import sys
sys.path.insert(0, ".")
import asyncio
from datetime import datetime, timezone
import numpy as np

from backend.db import init_pool, close_pool
from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory
from backend.plan.conjunction import fetch_catalog_tles, get_sat_epoch_dt_from_rec, compute_tle_scaled_screening_radius
from backend.propagation import propagate_positions_vectorized

async def run_wide_audit():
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
        
        sampled_points = [p for i, p in enumerate(timeline.points) if i % 10 == 0]
        
        closest_matches = []
        for point in sampled_points:
            dt_epoch = datetime.fromisoformat(point.timestamp)
            traj_pos = np.array(point.pos_eci, dtype=float)
            traj_vel = np.array(point.vel_eci, dtype=float)
            
            propagated = propagate_positions_vectorized(catalog, at_time=dt_epoch)
            
            for sat_rec in propagated:
                sat_pos = np.array([sat_rec["eci_x_km"], sat_rec["eci_y_km"], sat_rec["eci_z_km"]], dtype=float)
                dist_km = float(np.linalg.norm(traj_pos - sat_pos))
                
                tle_dt = get_sat_epoch_dt_from_rec(sat_rec)
                age_days = max(0.0, (dt_epoch - tle_dt).total_seconds() / 86400.0)
                sat_screening_radius_km, factor = compute_tle_scaled_screening_radius(age_days, base_radius_km=25.0)
                
                if dist_km <= 500.0:
                    sat_vel = np.array([sat_rec["eci_vx_kms"], sat_rec["eci_vy_kms"], sat_rec["eci_vz_kms"]], dtype=float)
                    rel_vel_kms = float(np.linalg.norm(traj_vel - sat_vel))
                    closest_matches.append({
                        "norad_id": sat_rec["norad_id"],
                        "name": sat_rec["name"],
                        "object_type": sat_rec["object_type"],
                        "t_sec": point.t_sec,
                        "timestamp": point.timestamp,
                        "dist_km": dist_km,
                        "rel_vel_kms": rel_vel_kms,
                        "tle_age_days": age_days,
                        "scaled_radius_km": sat_screening_radius_km,
                        "flagged_by_scaled_radius": dist_km <= sat_screening_radius_km
                    })
                    
        closest_matches.sort(key=lambda m: m["dist_km"])
        
        # Deduplicate by NORAD ID taking closest approach
        unique_matches = {}
        for m in closest_matches:
            nid = m["norad_id"]
            if nid not in unique_matches or m["dist_km"] < unique_matches[nid]["dist_km"]:
                unique_matches[nid] = m
                
        sorted_unique = sorted(unique_matches.values(), key=lambda m: m["dist_km"])
        
        print("=== NEAREST CATALOG OBJECTS ALONG ASCENT CORRIDOR ===")
        print(f"Total Objects Analyzed: {len(catalog)}")
        print(f"Objects within 500km Watch Radius: {len(sorted_unique)}")
        print("\nTop 10 Closest Catalog Objects:")
        for m in sorted_unique[:10]:
            print(f"  - NORAD {m['norad_id']} ({m['name']}) [{m['object_type']}]")
            print(f"    Miss Distance: {m['dist_km']:.2f} km | Rel V: {m['rel_vel_kms']:.2f} km/s | Time: t={m['t_sec']:.0f}s")
            print(f"    TLE Age: {m['tle_age_days']:.2f} days | Scaled Radius: {m['scaled_radius_km']:.2f} km | Flagged: {m['flagged_by_scaled_radius']}")
            print()
            
    await close_pool()

if __name__ == "__main__":
    asyncio.run(run_wide_audit())
