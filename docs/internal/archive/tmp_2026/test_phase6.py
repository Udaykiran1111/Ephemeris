"""
Phase 6 Verification Script - 3-DOF Trajectory Telemetry Integration Test
"""
import sys
import os
from datetime import datetime, timezone

# Ensure root directory is on PYTHONPATH
sys.path.insert(0, os.path.abspath("."))

from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory_timeline

def test_phase6_telemetry():
    print("--- Starting Phase 6 Trajectory Telemetry Verification ---")
    
    req = LaunchPlanRequest(
        name="Telemetry Verification Flight",
        launch_site_lat=28.562,
        launch_site_lon=-80.577,
        target_apogee_km=300.0,
        target_perigee_km=200.0,
        target_inclination_deg=28.5,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc),
        payload_mass_kg=1500.0
    )
    
    timeline = build_trajectory_timeline(req)
    
    print(f"Plan Name: {timeline.plan_name}")
    print(f"Vehicle Class: {timeline.vehicle_class}")
    print(f"Duration (s): {timeline.duration_sec}")
    print(f"Final Altitude (km): {timeline.final_alt_km:.2f}")
    print(f"Final Velocity (km/s): {timeline.final_vel_kms:.3f}")
    print(f"Achievable Perigee (km): {timeline.achievable_perigee_km:.1f}")
    print(f"Achievable Apogee (km): {timeline.achievable_apogee_km:.1f}")
    
    # Verify Telemetry Points
    points = timeline.points
    print(f"Total Telemetry Points Generated: {len(points)}")
    assert len(points) > 50, "Telemetry points count lower than expected!"
    
    first_point = points[0]
    last_point = points[-1]
    print(f"First Point: t={first_point.t_sec}s, Alt={first_point.alt_km:.2f}km, ECI Pos={[round(c, 1) for c in first_point.pos_eci]}")
    print(f"Last Point: t={last_point.t_sec}s, Alt={last_point.alt_km:.2f}km, ECI Vel={[round(c, 3) for c in last_point.vel_eci]}")
    
    assert first_point.alt_km >= 0.0, "Initial altitude invalid!"
    assert last_point.alt_km > 100.0, "Final insertion altitude lower than Karman line!"
    assert timeline.achievable_perigee_km > 0.0, "Achievable perigee should be physically positive bound orbit!"
    
    print("\n--- Phase 6 Verification Complete! ALL CHECKS PASSED ---")

if __name__ == "__main__":
    test_phase6_telemetry()
