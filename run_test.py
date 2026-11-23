import json
from datetime import datetime, timezone
import numpy as np

from backend.plan.models import LaunchPlanRequest
from backend.plan.trajectory import build_trajectory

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

timeline = build_trajectory(req)

print("=== RAW RESPONSE SUMMARY ===")
print(f"plan_name: {timeline.plan_name}")
print(f"vehicle_class: {timeline.vehicle_class}")
print(f"liftoff_time: {timeline.liftoff_time}")
print(f"duration_sec: {timeline.duration_sec}")
print(f"final_alt_km: {timeline.final_alt_km}")
print(f"final_vel_kms: {timeline.final_vel_kms}")
print(f"total_points: {len(timeline.points)}")

final_point = timeline.points[-1]
print("\n=== RAW FINAL STATE VECTOR (AT INSERTION) ===")
final_dict = {
    "t_sec": final_point.t_sec,
    "timestamp": final_point.timestamp,
    "alt_km": final_point.alt_km,
    "pos_eci": final_point.pos_eci,
    "vel_eci": final_point.vel_eci
}
print(json.dumps(final_dict, indent=2))

# Independent Orbital Mechanics Calculation
MU = 398600.4418      # km^3 / s^2
R_EARTH = 6378.137     # km

r_vec = np.array(final_point.pos_eci, dtype=float)
v_vec = np.array(final_point.vel_eci, dtype=float)

r_mag = np.linalg.norm(r_vec)
v_mag = np.linalg.norm(v_vec)

epsilon = (v_mag**2)/2.0 - MU/r_mag
a = -MU / (2.0 * epsilon)

# Specific angular momentum vector
h_vec = np.cross(r_vec, v_vec)
h_mag = np.linalg.norm(h_vec)

# Eccentricity vector
e_vec = (1.0 / MU) * ((v_mag**2 - MU/r_mag) * r_vec - np.dot(r_vec, v_vec) * v_vec)
e_mag = np.linalg.norm(e_vec)

r_perigee_km = a * (1.0 - e_mag) - R_EARTH
r_apogee_km = a * (1.0 + e_mag) - R_EARTH

results_str = f"""=== RAW RESPONSE SUMMARY ===
plan_name: {timeline.plan_name}
vehicle_class: {timeline.vehicle_class}
liftoff_time: {timeline.liftoff_time}
duration_sec: {timeline.duration_sec}
final_alt_km: {timeline.final_alt_km}
final_vel_kms: {timeline.final_vel_kms}
total_points: {len(timeline.points)}

=== RAW FINAL STATE VECTOR (AT INSERTION) ===
{json.dumps(final_dict, indent=2)}

=== INDEPENDENT MANUAL ORBITAL CALCULATION ===
Position vector r_eci (km)    = {r_vec.tolist()}
Velocity vector v_eci (km/s)  = {v_vec.tolist()}
Radius magnitude r            = {r_mag:.6f} km
Velocity magnitude v          = {v_mag:.6f} km/s
Specific Orbital Energy eps   = {epsilon:.6f} km^2/s^2
Semi-Major Axis a             = {a:.6f} km
Angular Momentum |h|          = {h_mag:.6f} km^2/s
Eccentricity e                = {e_mag:.6f}
Calculated Perigee Altitude   = {r_perigee_km:.6f} km
Calculated Apogee Altitude    = {r_apogee_km:.6f} km
"""

print(results_str)

with open("out.txt", "w", encoding="utf-8") as f:
    f.write(results_str)
