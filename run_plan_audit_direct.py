import json
import math
from datetime import datetime, timezone
import numpy as np

# Directly import backend modules
from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory

# 1. Define Request Parameters (Cape Canaveral, current UTC timestamp, falcon9_leo)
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

# 2. Call build_trajectory to simulate ascent
timeline = build_trajectory(req)
final_point = timeline.points[-1]

# 3. Independent Hand Orbital Mechanics Calculation
MU = 398600.4418       # Earth gravitational parameter km^3 / s^2
R_EARTH = 6378.137      # Earth equatorial radius km

r_vec = np.array(final_point.pos_eci, dtype=float)
v_vec = np.array(final_point.vel_eci, dtype=float)

r_mag = float(np.linalg.norm(r_vec))
v_mag = float(np.linalg.norm(v_vec))

# Specific orbital energy: epsilon = v^2/2 - mu/r
epsilon = (v_mag**2) / 2.0 - MU / r_mag

# Semi-major axis: a = -mu / (2 * epsilon)
a = -MU / (2.0 * epsilon)

# Angular momentum vector: h = r x v
h_vec = np.cross(r_vec, v_vec)
h_mag = float(np.linalg.norm(h_vec))

# Eccentricity vector: e = (1/mu) * ((v^2 - mu/r)*r - (r . v)*v)
e_vec = (1.0 / MU) * ((v_mag**2 - MU / r_mag) * r_vec - np.dot(r_vec, v_vec) * v_vec)
e_mag = float(np.linalg.norm(e_vec))

# Perigee & Apogee Altitudes
r_perigee_km = a * (1.0 - e_mag) - R_EARTH
r_apogee_km = a * (1.0 + e_mag) - R_EARTH

output_data = {
    "request": {
        "name": req.name,
        "launch_site": f"Cape Canaveral ({req.launch_site_lat}° N, {req.launch_site_lon}° E)",
        "candidate_launch_time": req.candidate_launch_time.isoformat(),
        "vehicle_class": req.vehicle_class,
        "target_apogee_km": req.target_apogee_km,
        "target_perigee_km": req.target_perigee_km,
        "target_inclination_deg": req.target_inclination_deg
    },
    "trajectory_summary": {
        "duration_sec": timeline.duration_sec,
        "final_alt_km": timeline.final_alt_km,
        "final_vel_kms": timeline.final_vel_kms,
        "total_points": len(timeline.points)
    },
    "final_state_vector": {
        "t_sec": final_point.t_sec,
        "timestamp": final_point.timestamp,
        "alt_km": final_point.alt_km,
        "pos_eci_km": final_point.pos_eci,
        "vel_eci_kms": final_point.vel_eci
    },
    "hand_calculations": {
        "r_mag_km": r_mag,
        "v_mag_kms": v_mag,
        "specific_orbital_energy_eps": epsilon,
        "semi_major_axis_a_km": a,
        "angular_momentum_h_mag": h_mag,
        "eccentricity_e": e_mag,
        "perigee_altitude_km": r_perigee_km,
        "apogee_altitude_km": r_apogee_km,
        "is_bound_orbit": bool(epsilon < 0),
        "is_above_surface": bool(r_perigee_km > 0)
    }
}

with open("audit_results.json", "w", encoding="utf-8") as f:
    json.dump(output_data, f, indent=2)

print("AUDIT_COMPLETE")
