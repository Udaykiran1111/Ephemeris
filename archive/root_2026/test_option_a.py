import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import math
import numpy as np
from datetime import datetime, timezone
from backend.plan.trajectory import REFERENCE_VEHICLES
from backend.plan.physics import MultiStageAscentSimulator, MU, R_EARTH

def run_test():
    res_str = ""
    now = datetime.now(timezone.utc)

    # Test 1: Falcon 9 LEO (target 300km)
    spec_f9 = REFERENCE_VEHICLES['falcon9_leo']
    sim_f9 = MultiStageAscentSimulator(
        lat_deg=28.562,
        lon_deg=-80.577,
        target_inc_deg=28.5,
        stages=spec_f9["stages"],
        cd_area_m2=spec_f9["cd_area_m2"],
        t_pitch_s=spec_f9["t_pitch_s"],
        pitch_angle_deg=spec_f9["pitch_angle_deg"],
        pitch_exponent=spec_f9.get("pitch_exponent", 0.45),
        target_alt_km=300.0,
    )
    raw_f9 = sim_f9.simulate(dt_s=1.0)
    final_state_f9 = raw_f9[-1][1]
    pos_f9 = final_state_f9[0:3]
    vel_f9 = final_state_f9[3:6]
    r_f9 = np.linalg.norm(pos_f9)
    v_f9 = np.linalg.norm(vel_f9)
    h_vec_f9 = np.cross(pos_f9, vel_f9)
    h_f9 = np.linalg.norm(h_vec_f9)
    energy_f9 = 0.5 * v_f9 * v_f9 - MU / r_f9
    sma_f9 = -MU / (2.0 * energy_f9)
    ecc_f9 = math.sqrt(max(0.0, 1.0 + (2.0 * energy_f9 * h_f9 * h_f9) / (MU * MU)))
    perigee_f9 = sma_f9 * (1.0 - ecc_f9) - R_EARTH
    apogee_f9 = sma_f9 * (1.0 + ecc_f9) - R_EARTH

    res_str += "=== FALCON 9 LEO (Target 300km) ===\n"
    res_str += f"Termination Reason: {getattr(sim_f9, 'last_termination_reason', 'unknown')}\n"
    res_str += f"Duration: {raw_f9[-1][0]:.1f}s\n"
    res_str += f"Insertion Alt: {raw_f9[-1][2]:.2f} km\n"
    res_str += f"Insertion Vel: {v_f9:.3f} km/s\n"
    res_str += f"Perigee: {perigee_f9:.2f} km\n"
    res_str += f"Apogee: {apogee_f9:.2f} km\n"
    res_str += f"Apogee-Perigee Spread: {apogee_f9 - perigee_f9:.2f} km\n"
    res_str += f"Eccentricity e: {ecc_f9:.4f}\n\n"

    # Test 2: PSLV SSO (target 600km)
    spec_pslv = REFERENCE_VEHICLES['pslv_sso']
    sim_pslv = MultiStageAscentSimulator(
        lat_deg=13.720,
        lon_deg=80.230,
        target_inc_deg=97.4,
        stages=spec_pslv["stages"],
        cd_area_m2=spec_pslv["cd_area_m2"],
        t_pitch_s=spec_pslv["t_pitch_s"],
        pitch_angle_deg=spec_pslv["pitch_angle_deg"],
        pitch_exponent=spec_pslv.get("pitch_exponent", 0.4),
        target_alt_km=600.0,
    )
    raw_pslv = sim_pslv.simulate(dt_s=1.0)
    final_state_pslv = raw_pslv[-1][1]
    pos_p = final_state_pslv[0:3]
    vel_p = final_state_pslv[3:6]
    r_p = np.linalg.norm(pos_p)
    v_p = np.linalg.norm(vel_p)
    h_vec_p = np.cross(pos_p, vel_p)
    h_p = np.linalg.norm(h_vec_p)
    energy_p = 0.5 * v_p * v_p - MU / r_p
    sma_p = -MU / (2.0 * energy_p)
    ecc_p = math.sqrt(max(0.0, 1.0 + (2.0 * energy_p * h_p * h_p) / (MU * MU)))
    perigee_p = sma_p * (1.0 - ecc_p) - R_EARTH
    apogee_p = sma_p * (1.0 + ecc_p) - R_EARTH

    res_str += "=== PSLV SSO (Target 600km) ===\n"
    res_str += f"Termination Reason: {getattr(sim_pslv, 'last_termination_reason', 'unknown')}\n"
    res_str += f"Duration: {raw_pslv[-1][0]:.1f}s\n"
    res_str += f"Insertion Alt: {raw_pslv[-1][2]:.2f} km\n"
    res_str += f"Insertion Vel: {v_p:.3f} km/s\n"
    res_str += f"Perigee: {perigee_p:.2f} km\n"
    res_str += f"Apogee: {apogee_p:.2f} km\n"
    res_str += f"Apogee-Perigee Spread: {apogee_p - perigee_p:.2f} km\n"
    res_str += f"Eccentricity e: {ecc_p:.4f}\n"

    with open('test_option_a_result.txt', 'w') as f:
        f.write(res_str)

if __name__ == '__main__':
    run_test()
