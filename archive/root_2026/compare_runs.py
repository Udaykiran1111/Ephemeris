import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import math
import numpy as np
from datetime import datetime, timezone
from backend.plan.trajectory import REFERENCE_VEHICLES
from backend.plan.physics import MultiStageAscentSimulator, MU, R_EARTH

def run_comparison():
    now = datetime.now(timezone.utc)
    spec = REFERENCE_VEHICLES['falcon9_leo']

    # Run 1: Target 300km / 250km (Mean target alt: 275km)
    sim1 = MultiStageAscentSimulator(
        lat_deg=28.562,
        lon_deg=-80.577,
        target_inc_deg=28.5,
        stages=spec["stages"],
        cd_area_m2=spec["cd_area_m2"],
        t_pitch_s=spec["t_pitch_s"],
        pitch_angle_deg=spec["pitch_angle_deg"],
        pitch_exponent=spec.get("pitch_exponent", 0.45),
        target_alt_km=275.0, # (300 + 250) / 2
    )
    raw1 = sim1.simulate(dt_s=1.0)
    t1, state1, alt1 = raw1[-1]
    pos1 = state1[0:3]
    vel1 = state1[3:6]
    r1 = np.linalg.norm(pos1)
    v1 = np.linalg.norm(vel1)
    h_vec1 = np.cross(pos1, vel1)
    h1 = np.linalg.norm(h_vec1)
    energy1 = 0.5 * v1 * v1 - MU / r1
    sma1 = -MU / (2.0 * energy1)
    ecc1 = math.sqrt(max(0.0, 1.0 + (2.0 * energy1 * h1 * h1) / (MU * MU)))
    perigee1 = sma1 * (1.0 - ecc1) - R_EARTH
    apogee1 = sma1 * (1.0 + ecc1) - R_EARTH

    # Run 2: Target 700km / 400km (Mean target alt: 550km)
    sim2 = MultiStageAscentSimulator(
        lat_deg=28.562,
        lon_deg=-80.577,
        target_inc_deg=28.5,
        stages=spec["stages"],
        cd_area_m2=spec["cd_area_m2"],
        t_pitch_s=spec["t_pitch_s"],
        pitch_angle_deg=spec["pitch_angle_deg"],
        pitch_exponent=spec.get("pitch_exponent", 0.45),
        target_alt_km=550.0, # (700 + 400) / 2
    )
    raw2 = sim2.simulate(dt_s=1.0)
    t2, state2, alt2 = raw2[-1]
    pos2 = state2[0:3]
    vel2 = state2[3:6]
    r2 = np.linalg.norm(pos2)
    v2 = np.linalg.norm(vel2)
    h_vec2 = np.cross(pos2, vel2)
    h2 = np.linalg.norm(h_vec2)
    energy2 = 0.5 * v2 * v2 - MU / r2
    sma2 = -MU / (2.0 * energy2)
    ecc2 = math.sqrt(max(0.0, 1.0 + (2.0 * energy2 * h2 * h2) / (MU * MU)))
    perigee2 = sma2 * (1.0 - ecc2) - R_EARTH
    apogee2 = sma2 * (1.0 + ecc2) - R_EARTH

    res_str = ""
    res_str += "=== RUN 1: Target Apogee 300km / Target Perigee 250km (Mean Target: 275km) ===\n"
    res_str += f"Raw Terminal State (t={t1:.1f}s):\n"
    res_str += f"  pos (km): [{state1[0]:.4f}, {state1[1]:.4f}, {state1[2]:.4f}]\n"
    res_str += f"  vel (km/s): [{state1[3]:.6f}, {state1[4]:.6f}, {state1[5]:.6f}]\n"
    res_str += f"  mass (kg): {state1[6]:.2f}\n"
    res_str += f"Terminal Altitude: {alt1:.2f} km | Speed: {v1:.4f} km/s\n"
    res_str += f"Achieved Perigee: {perigee1:.2f} km\n"
    res_str += f"Achieved Apogee: {apogee1:.2f} km\n"
    res_str += f"Achieved Eccentricity: {ecc1:.4f}\n"
    res_str += f"Error vs Requested Target:\n"
    res_str += f"  Perigee Error: |{perigee1:.2f} - 250.0| = {abs(perigee1 - 250.0):.2f} km\n"
    res_str += f"  Apogee Error:  |{apogee1:.2f} - 300.0| = {abs(apogee1 - 300.0):.2f} km\n\n"

    res_str += "=== RUN 2: Target Apogee 700km / Target Perigee 400km (Mean Target: 550km) ===\n"
    res_str += f"Raw Terminal State (t={t2:.1f}s):\n"
    res_str += f"  pos (km): [{state2[0]:.4f}, {state2[1]:.4f}, {state2[2]:.4f}]\n"
    res_str += f"  vel (km/s): [{state2[3]:.6f}, {state2[4]:.6f}, {state2[5]:.6f}]\n"
    res_str += f"  mass (kg): {state2[6]:.2f}\n"
    res_str += f"Terminal Altitude: {alt2:.2f} km | Speed: {v2:.4f} km/s\n"
    res_str += f"Achieved Perigee: {perigee2:.2f} km\n"
    res_str += f"Achieved Apogee: {apogee2:.2f} km\n"
    res_str += f"Achieved Eccentricity: {ecc2:.4f}\n"
    res_str += f"Error vs Requested Target:\n"
    res_str += f"  Perigee Error: |{perigee2:.2f} - 400.0| = {abs(perigee2 - 400.0):.2f} km\n"
    res_str += f"  Apogee Error:  |{apogee2:.2f} - 700.0| = {abs(apogee2 - 700.0):.2f} km\n"

    print(res_str)
    out_path = r"d:\Downloads\ephemeris1\compare_runs_result.txt"
    with open(out_path, "w") as f:
        f.write(res_str)

if __name__ == "__main__":
    run_comparison()
