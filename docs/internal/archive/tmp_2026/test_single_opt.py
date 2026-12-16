import sys
sys.path.insert(0, ".")
import math
import numpy as np

from backend.plan.physics import R_EARTH, MU, lat_lon_to_eci, gravity_acceleration, atmospheric_density, compute_local_frame, G0_KMS2
from backend.plan.trajectory import REFERENCE_VEHICLES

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
dt_s = 1.0

# Nominal Stage 1: 154s
# Stage 2: burn until Stage 2 propellant is consumed (107,500 kg)
t_s1 = s1.burn_time_s
current_stage_idx = 0

s2_propellant_left = s2.m_wet_kg - s2.m_dry_kg

trajectory = []

def deriv(t_curr, st):
    pos = st[0:3]
    vel = st[3:6]
    mass = st[6]
    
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
        
    stage = s1 if t_curr <= t_s1 else s2
    
    raw_thrust_kms2 = (stage.thrust_n / 1000.0) / max(mass, 1.0)
    max_thrust_kms2 = stage.max_g * G0_KMS2
    thrust_mag_kms2 = min(raw_thrust_kms2, max_thrust_kms2)
    
    throttle_ratio = thrust_mag_kms2 / max(raw_thrust_kms2, 1e-6)
    stage_mdot = (stage.m_wet_kg - stage.m_dry_kg) / stage.burn_time_s
    dm_dt = -stage_mdot * throttle_ratio
    
    east, north, up, horiz_dir = compute_local_frame(pos, azimuth_rad)
    
    if t_curr <= t_s1:
        # Stage 1 Guidance: pitch down from 2.5 deg to 55 deg pitch from vertical (35 deg above horizon)
        t_pitch = spec["t_pitch_s"]
        if t_curr < t_pitch:
            thrust_dir = up
        elif t_curr < t_pitch + 10.0:
            pitch_rad = math.radians(spec["pitch_angle_deg"]) * ((t_curr - t_pitch) / 10.0)
            thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
            thrust_dir /= np.linalg.norm(thrust_dir)
        else:
            progress = (t_curr - t_pitch) / max(t_s1 - t_pitch, 1.0)
            pitch_deg = spec["pitch_angle_deg"] + (55.0 - spec["pitch_angle_deg"]) * (progress ** spec["pitch_exponent"])
            pitch_rad = math.radians(pitch_deg)
            thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
            thrust_dir /= np.linalg.norm(thrust_dir)
    else:
        # Stage 2 Vacuum Guidance: Pitch down from 35 deg above horizon to local horizontal (0 deg above horizon)
        # progress_s2 tracks mass consumed from stage 2 wet mass down to dry mass
        s2_mass_consumed = s2.m_wet_kg - (mass - s1.m_dry_kg) # wait, after S1 separation, mass is in [127000, 19500]
        # mass after S1 separation is in [s2.m_wet_kg, s2.m_dry_kg]
        s2_prop_burned = s2.m_wet_kg - mass
        progress_s2 = max(0.0, min(1.0, s2_prop_burned / (s2.m_wet_kg - s2.m_dry_kg)))
        
        elev_angle_deg = 35.0 * (1.0 - (progress_s2 ** 0.55))
        pitch_from_up = math.radians(90.0 - elev_angle_deg)
        thrust_dir = math.cos(pitch_from_up) * up + math.sin(pitch_from_up) * horiz_dir
        thrust_dir /= np.linalg.norm(thrust_dir)
        
    a_t = thrust_mag_kms2 * thrust_dir
    a_tot = a_g + a_d + a_t
    return np.array([vel[0], vel[1], vel[2], a_tot[0], a_tot[1], a_tot[2], dm_dt])

# Run simulation
s1_separated = False

while True:
    if t >= t_s1 and not s1_separated:
        state[6] -= s1.m_dry_kg
        s1_separated = True
        
    alt_km = np.linalg.norm(state[0:3]) - R_EARTH
    trajectory.append((t, state.copy(), alt_km))
    
    # Check if Stage 2 propellant is fully burned
    if s1_separated and state[6] <= s2.m_dry_kg + 0.1:
        break
        
    k1 = deriv(t, state)
    k2 = deriv(t + 0.5*dt_s, state + 0.5*dt_s*k1)
    k3 = deriv(t + 0.5*dt_s, state + 0.5*dt_s*k2)
    k4 = deriv(t + dt_s, state + dt_s*k3)
    
    state += (dt_s / 6.0) * (k1 + 2.0*k2 + 2.0*k3 + k4)
    t += dt_s
    
    if t > 1000:
        break

final_state = state
r_vec = final_state[0:3]
v_vec = final_state[3:6]

r_mag = np.linalg.norm(r_vec)
v_mag = np.linalg.norm(v_vec)
alt_final = r_mag - R_EARTH

eps = (v_mag**2)/2.0 - MU/r_mag
a = -MU / (2.0 * eps)
e_vec = (1.0 / MU) * ((v_mag**2 - MU/r_mag)*r_vec - np.dot(r_vec, v_vec)*v_vec)
e = np.linalg.norm(e_vec)

r_perigee = a * (1 - e) - R_EARTH
r_apogee = a * (1 + e) - R_EARTH

print("=== SINGLE PROPELLANT-DRIVEN SIMULATION ===")
print(f"Final Time: {t:.1f} s")
print(f"Final Mass: {final_state[6]:.1f} kg (Dry Mass target: {s2.m_dry_kg} kg)")
print(f"Final Alt: {alt_final:.2f} km")
print(f"Final Vel: {v_mag:.4f} km/s")
print(f"Eps: {eps:.4f} km^2/s^2")
print(f"Semi-major axis a: {a:.2f} km")
print(f"Eccentricity e: {e:.4f}")
print(f"Perigee Alt: {r_perigee:.2f} km")
print(f"Apogee Alt: {r_apogee:.2f} km")
