import json
import math
import sys
import traceback

with open("audit_error.txt", "w") as f:
    f.write("STEP 1: Script started\n")

try:
    from datetime import datetime, timezone
    import numpy as np

    with open("audit_error.txt", "a") as f:
        f.write("STEP 2: Imports success\n")

    from backend.plan.models import LaunchPlanRequest
    from backend.plan.trajectory import build_trajectory

    with open("audit_error.txt", "a") as f:
        f.write("STEP 3: Plan modules imported\n")

    req = LaunchPlanRequest(
        name="Fresh Real Launch Audit",
        launch_site_lat=28.5721,
        launch_site_lon=-80.6480,
        target_apogee_km=300.0,
        target_perigee_km=200.0,
        target_inclination_deg=28.5,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime(2026, 8, 15, 6, 44, 49, tzinfo=timezone.utc)
    )

    with open("audit_error.txt", "a") as f:
        f.write("STEP 4: Request created\n")

    timeline = build_trajectory(req)

    with open("audit_error.txt", "a") as f:
        f.write(f"STEP 5: Simulation done ({len(timeline.points)} points)\n")

    final_point = timeline.points[-1]

    MU = 398600.4418
    R_EARTH = 6378.137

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

    res = {
        "plan_name": timeline.plan_name,
        "vehicle_class": timeline.vehicle_class,
        "liftoff_time": timeline.liftoff_time,
        "duration_sec": timeline.duration_sec,
        "final_alt_km": timeline.final_alt_km,
        "final_vel_kms": timeline.final_vel_kms,
        "total_points": len(timeline.points),
        "final_point": {
            "t_sec": final_point.t_sec,
            "timestamp": final_point.timestamp,
            "alt_km": final_point.alt_km,
            "pos_eci": final_point.pos_eci,
            "vel_eci": final_point.vel_eci
        },
        "calculations": {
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

    with open("audit_output.json", "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)

    with open("audit_error.txt", "a") as f:
        f.write("STEP 6: Output written successfully\n")

except Exception as e:
    with open("audit_error.txt", "a") as f:
        f.write(f"ERROR: {str(e)}\n{traceback.format_exc()}\n")
