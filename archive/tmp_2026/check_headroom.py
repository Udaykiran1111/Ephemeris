import sys
sys.path.insert(0, ".")
import math
import numpy as np

from backend.plan.physics import R_EARTH, MU, lat_lon_to_eci, gravity_acceleration, atmospheric_density, compute_local_frame, G0_KMS2
from backend.plan.trajectory import REFERENCE_VEHICLES, build_trajectory
from backend.plan.models import LaunchPlanRequest
from datetime import datetime, timezone

def test_cutoff(v_target_kms: float):
    spec = REFERENCE_VEHICLES["falcon9_leo"]
    stages = spec["stages"]

    s1 = stages[0]
    s2 = stages[1]

    lat_deg = 28.5721
    lon_deg = -80.6480
    target_inc_deg = 28.5

    phi = math.radians(lat_deg)
    inc = math.radians(target_inc_deg)
    cos_az = math.cos(inc) / max(math.cos(phi), 1e-6)
    azimuth_rad = math.acos(max(-1.0, min(1.0, cos_az)))

    pos0, vel0 = lat_lon_to_eci(lat_deg, lon_deg, 0.0)
    total_wet_mass = s1.m_wet_kg + s2.m_wet_kg

    state = np.array([pos0[0], pos0[1], pos0[2], vel0[0], vel0[1], vel0[2], total_wet_mass], dtype=float)

    t = 0.0
    dt_s = 0.5

    t_s1 = s1.burn_time_s
    s1_separated = False
    final_dry_mass = s2.m_dry_kg

    while True:
        if t >= t_s1 and not s1_separated:
            state[6] -= s1.m_dry_kg
            s1_separated = True

        v_curr = np.linalg.norm(state[3:6])
        if s1_separated and (v_curr >= v_target_kms or state[6] <= final_dry_mass + 0.5):
            break

        pos = state[0:3]
        vel = state[3:6]
        mass = state[6]
        r = np.linalg.norm(pos)
        v = np.linalg.norm(vel)
        alt = max(r - R_EARTH, 0.0)

        a_g = gravity_acceleration(pos)
        a_d = np.zeros(3)
        if alt <= 100.0 and v > 1e-3:
            rho = atmospheric_density(alt)
            area_km2 = spec["cd_area_m2"] * 1e-6
            drag_mag = 0.5 * rho * (v * v) * area_km2 / max(mass, 1.0)
            a_d = -drag_mag * (vel / v)

        stage = s1 if t <= t_s1 else s2
        raw_thrust_kms2 = (stage.thrust_n / 1000.0) / max(mass, 1.0)
        max_thrust_kms2 = stage.max_g * G0_KMS2
        thrust_mag_kms2 = min(raw_thrust_kms2, max_thrust_kms2)
        min_throttle = 0.60
        throttle_ratio = max(min_throttle, min(1.0, thrust_mag_kms2 / max(raw_thrust_kms2, 1e-6)))
        dm_dt = -stage.mdot * throttle_ratio

        east, north, up, horiz_dir = compute_local_frame(pos, azimuth_rad)

        if t <= t_s1:
            t_pitch = spec["t_pitch_s"]
            if t < t_pitch:
                thrust_dir = up
            elif t < t_pitch + 10.0:
                pitch_rad = math.radians(spec["pitch_angle_deg"]) * ((t - t_pitch) / 10.0)
                thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                thrust_dir /= np.linalg.norm(thrust_dir)
            else:
                progress = (t - t_pitch) / max(t_s1 - t_pitch, 1.0)
                pitch_deg = spec["pitch_angle_deg"] + (55.0 - spec["pitch_angle_deg"]) * (progress ** spec["pitch_exponent"])
                pitch_rad = math.radians(pitch_deg)
                thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                thrust_dir /= np.linalg.norm(thrust_dir)
        else:
            s2_prop_burned = s2.m_wet_kg - mass
            s2_total_prop = max(s2.m_wet_kg - s2.m_dry_kg, 1.0)
            progress_s2 = max(0.0, min(1.0, s2_prop_burned / s2_total_prop))
            elev_angle_deg = 35.0 * (1.0 - (progress_s2 ** 0.55))
            pitch_from_up = math.radians(90.0 - elev_angle_deg)
            thrust_dir = math.cos(pitch_from_up) * up + math.sin(pitch_from_up) * horiz_dir
            thrust_dir /= np.linalg.norm(thrust_dir)

        a_t = thrust_mag_kms2 * thrust_dir
        a_tot = a_g + a_d + a_t
        deriv = np.array([vel[0], vel[1], vel[2], a_tot[0], a_tot[1], a_tot[2], dm_dt])
        state += deriv * dt_s
        t += dt_s
        if t > 1000: break

    r_vec = state[0:3]
    v_vec = state[3:6]
    r_mag = np.linalg.norm(r_vec)
    v_mag = np.linalg.norm(v_vec)
    eps = (v_mag**2)/2.0 - MU/r_mag
    a = -MU / (2.0 * eps)
    e_vec = (1.0 / MU) * ((v_mag**2 - MU/r_mag)*r_vec - np.dot(r_vec, v_vec)*v_vec)
    e = np.linalg.norm(e_vec)
    r_p = a * (1 - e) - R_EARTH
    r_a = a * (1 + e) - R_EARTH
    rem_prop = state[6] - s2.m_dry_kg

    return {
        "v_target": v_target_kms,
        "t_seco": t,
        "rem_prop_kg": max(0.0, rem_prop),
        "alt_km": r_mag - R_EARTH,
        "v_kms": v_mag,
        "perigee_km": r_p,
        "apogee_km": r_a,
    }

print("=== ACHIEVABLE ORBIT RANGE FOR FALCON9_LEO ===")
for v_t in [7.78, 7.82, 7.86, 7.90, 7.9534]:
    res = test_cutoff(v_t)
    print(f"Target Cutoff Vel: {res['v_target']:.4f} km/s -> SECO: {res['t_seco']:.1f}s, Unused Prop: {res['rem_prop_kg']:.1f} kg")
    print(f"   Orbit: {res['perigee_km']:.1f} km x {res['apogee_km']:.1f} km (Alt: {res['alt_km']:.1f} km)")
