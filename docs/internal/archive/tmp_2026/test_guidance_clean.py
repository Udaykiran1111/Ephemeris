import sys
sys.path.insert(0, ".")
import math
import numpy as np

from backend.plan.physics import R_EARTH, MU, lat_lon_to_eci, gravity_acceleration, atmospheric_density, compute_local_frame, G0_KMS2
from backend.plan.trajectory import REFERENCE_VEHICLES

def run_simulation(s1_pitch_end_deg=65.0, s2_pitch_start_deg=25.0, s2_pitch_end_deg=0.0, s2_burn_time_s=365.0):
    spec = REFERENCE_VEHICLES["falcon9_leo"]
    stages = spec["stages"]
    
    # Stage 1: 154s
    s1 = stages[0]
    # Stage 2: 340s nominal, set s2_burn_time_s to ensure full propellant burn under throttling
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
    t_s2_total = s2_burn_time_s
    total_time = t_s1 + t_s2_total
    
    current_stage_idx = 0
    t_stage_boundary = t_s1
    
    trajectory = []
    
    def deriv(t_curr, st):
        nonlocal current_stage_idx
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
            
        stage = s1 if t_curr < t_s1 else s2
        
        raw_thrust_kms2 = (stage.thrust_n / 1000.0) / max(mass, 1.0)
        max_thrust_kms2 = stage.max_g * G0_KMS2
        thrust_mag_kms2 = min(raw_thrust_kms2, max_thrust_kms2)
        
        throttle_ratio = thrust_mag_kms2 / max(raw_thrust_kms2, 1e-6)
        
        # Calculate nominal mdot based on stage total propellant / s2_burn_time_s
        if t_curr < t_s1:
            stage_mdot = (s1.m_wet_kg - s1.m_dry_kg) / s1.burn_time_s
        else:
            stage_mdot = (s2.m_wet_kg - s2.m_dry_kg) / s2_burn_time_s
            
        dm_dt = -stage_mdot * throttle_ratio
        
        east, north, up, horiz_dir = compute_local_frame(pos, azimuth_rad)
        
        if t_curr <= t_s1:
            # Stage 1 Guidance
            t_pitch = spec["t_pitch_s"]
            if t_curr < t_pitch:
                thrust_dir = up
            elif t_curr < t_pitch + 10.0:
                pitch_rad = math.radians(spec["pitch_angle_deg"]) * ((t_curr - t_pitch) / 10.0)
                thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                thrust_dir /= np.linalg.norm(thrust_dir)
            else:
                progress = (t_curr - t_pitch) / max(t_s1 - t_pitch, 1.0)
                pitch_deg = spec["pitch_angle_deg"] + (s1_pitch_end_deg - spec["pitch_angle_deg"]) * (progress ** spec["pitch_exponent"])
                pitch_rad = math.radians(pitch_deg)
                thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                thrust_dir /= np.linalg.norm(thrust_dir)
        else:
            # Stage 2 Vacuum Guidance
            t_s2_elapsed = t_curr - t_s1
            progress_s2 = min(1.0, t_s2_elapsed / max(t_s2_total, 1.0))
            
            # Linear/power pitch down from s2_pitch_start_deg to s2_pitch_end_deg (elevation above horizon)
            elev_angle_deg = s2_pitch_start_deg + (s2_pitch_end_deg - s2_pitch_start_deg) * (progress_s2 ** 0.8)
            pitch_from_up = math.radians(90.0 - elev_angle_deg)
            thrust_dir = math.cos(pitch_from_up) * up + math.sin(pitch_from_up) * horiz_dir
            thrust_dir /= np.linalg.norm(thrust_dir)
            
        a_t = thrust_mag_kms2 * thrust_dir
        a_tot = a_g + a_d + a_t
        return np.array([vel[0], vel[1], vel[2], a_tot[0], a_tot[1], a_tot[2], dm_dt])

    while t <= total_time:
        if t >= t_s1 and current_stage_idx == 0:
            state[6] -= s1.m_dry_kg  # Stage 1 separation
            current_stage_idx = 1
            
        alt_km = np.linalg.norm(state[0:3]) - R_EARTH
        trajectory.append((t, state.copy(), alt_km))
        
        k1 = deriv(t, state)
        k2 = deriv(t + 0.5*dt_s, state + 0.5*dt_s*k1)
        k3 = deriv(t + 0.5*dt_s, state + 0.5*dt_s*k2)
        k4 = deriv(t + dt_s, state + dt_s*k3)
        
        state += (dt_s / 6.0) * (k1 + 2.0*k2 + 2.0*k3 + k4)
        t += dt_s
        
    final_state = state
    r_vec = final_state[0:3]
    v_vec = final_state[3:6]
    m_final = final_state[6]
    
    r_mag = np.linalg.norm(r_vec)
    v_mag = np.linalg.norm(v_vec)
    alt_final = r_mag - R_EARTH
    
    eps = (v_mag**2)/2.0 - MU/r_mag
    a = -MU / (2.0 * eps)
    e_vec = (1.0 / MU) * ((v_mag**2 - MU/r_mag)*r_vec - np.dot(r_vec, v_vec)*v_vec)
    e = np.linalg.norm(e_vec)
    
    r_perigee = a * (1 - e) - R_EARTH
    r_apogee = a * (1 + e) - R_EARTH
    
    return {
        "final_time": t,
        "final_mass": m_final,
        "dry_mass": s2.m_dry_kg,
        "unburned_prop": m_final - s2.m_dry_kg,
        "alt_final": alt_final,
        "v_final": v_mag,
        "eps": eps,
        "semi_major_a": a,
        "eccentricity": e,
        "perigee_alt": r_perigee,
        "apogee_alt": r_apogee
    }

for s1_p in [60.0, 65.0, 70.0]:
    for s2_start in [25.0, 20.0, 15.0]:
        for s2_end in [2.0, 0.0, -2.0]:
            for s2_t in [360.0, 370.0, 380.0]:
                res = run_simulation(s1_p, s2_start, s2_end, s2_t)
                if res["perigee_alt"] > 150.0 and 180.0 <= res["alt_final"] <= 350.0:
                    print(f"MATCH: s1_p={s1_p}, s2_start={s2_start}, s2_end={s2_end}, s2_time={s2_t}")
                    print(f"  -> Alt: {res['alt_final']:.2f} km, Vel: {res['v_final']:.4f} km/s")
                    print(f"  -> Perigee: {res['perigee_alt']:.2f} km, Apogee: {res['apogee_alt']:.2f} km")
                    print(f"  -> Unburned Propellant: {res['unburned_prop']:.1f} kg")
                    print("-" * 50)
