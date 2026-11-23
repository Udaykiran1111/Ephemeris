import json
from datetime import datetime, timezone
import numpy as np

from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory

MU = 398600.4418       # Earth gravitational parameter km^3 / s^2
R_EARTH = 6378.137      # Earth equatorial radius km

def evaluate_run(name: str, target_apogee: float, target_perigee: float) -> dict:
    req = LaunchPlanRequest(
        name=name,
        launch_site_lat=28.5721,
        launch_site_lon=-80.6480,
        target_apogee_km=target_apogee,
        target_perigee_km=target_perigee,
        target_inclination_deg=28.5,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime(2026, 8, 15, 6, 44, 49, tzinfo=timezone.utc)
    )

    timeline = build_trajectory(req)
    final_point = timeline.points[-1]

    r_vec = np.array(final_point.pos_eci, dtype=float)
    v_vec = np.array(final_point.vel_eci, dtype=float)

    r_mag = float(np.linalg.norm(r_vec))
    v_mag = float(np.linalg.norm(v_vec))

    epsilon = (v_mag**2) / 2.0 - MU / r_mag
    a = -MU / (2.0 * epsilon)

    h_vec = np.cross(r_vec, v_vec)
    h_mag = float(np.linalg.norm(h_vec))

    e_vec = (1.0 / MU) * ((v_mag**2 - MU / r_mag) * r_vec - np.dot(r_vec, v_vec) * v_vec)
    e_mag = float(np.linalg.norm(e_vec))

    r_perigee_km = a * (1.0 - e_mag) - R_EARTH
    r_apogee_km = a * (1.0 + e_mag) - R_EARTH

    return {
        "target_apogee_km": target_apogee,
        "target_perigee_km": target_perigee,
        "duration_sec": timeline.duration_sec,
        "final_alt_km": timeline.final_alt_km,
        "final_vel_kms": timeline.final_vel_kms,
        "total_points": len(timeline.points),
        "raw_terminal_state": {
            "t_sec": final_point.t_sec,
            "timestamp": final_point.timestamp,
            "alt_km": final_point.alt_km,
            "pos_eci": final_point.pos_eci,
            "vel_eci": final_point.vel_eci
        },
        "hand_calculations": {
            "r_mag_km": r_mag,
            "v_mag_kms": v_mag,
            "epsilon_km2_s2": epsilon,
            "semi_major_axis_a_km": a,
            "angular_momentum_h_mag": h_mag,
            "eccentricity_e": e_mag,
            "perigee_alt_km": r_perigee_km,
            "apogee_alt_km": r_apogee_km
        }
    }

run1 = evaluate_run("Target 300x200", 300.0, 200.0)
run2 = evaluate_run("Target 1200x600", 1200.0, 600.0)

res = {
    "Run_1_Target_300_200": run1,
    "Run_2_Target_1200_600": run2
}

with open("compare_results.json", "w", encoding="utf-8") as f:
    json.dump(res, f, indent=2)

print("COMPARE_COMPLETE")
