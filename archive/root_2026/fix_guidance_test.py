import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import math
import numpy as np

R_EARTH = 6371.0
MU = 398600.4418
G0_KMS2 = 0.00980665

from backend.plan.physics import REFERENCE_VEHICLES, MultiStageAscentSimulator

def run_test():
    veh = REFERENCE_VEHICLES['pslv_sso']
    sim = MultiStageAscentSimulator(veh, target_alt_km=600.0)
    timeline = sim.simulate(28.562, -80.577, 97.4)

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'guidance_output.txt')
    with open(out_path, 'w') as f:
        f.write(f"Duration: {timeline.duration_sec:.1f}s\n")
        f.write(f"Final Alt: {timeline.final_alt_km:.2f} km\n")
        f.write(f"Final Vel: {timeline.final_vel_kms:.3f} km/s\n")
        f.write(f"Perigee: {timeline.achievable_perigee_km:.2f} km\n")
        f.write(f"Apogee: {timeline.achievable_apogee_km:.2f} km\n")
        hp = timeline.achievable_perigee_km
        ha = timeline.achievable_apogee_km
        e = (ha - hp) / (2 * 6371.0 + ha + hp)
        f.write(f"Eccentricity e: {e:.4f}\n\n")

        f.write("Time(s) | Alt(km) | Vel(km/s) | RadialVel(km/s)\n")
        f.write("-" * 50 + "\n")
        for p in timeline.points[::10]:
            pos = np.array(p.pos_eci)
            vel = np.array(p.vel_eci)
            r = np.linalg.norm(pos)
            v = np.linalg.norm(vel)
            v_r = np.dot(pos, vel) / r
            f.write(f"{p.t_sec:6.1f} | {p.alt_km:7.2f} | {v:9.3f} | {v_r:16.3f}\n")

if __name__ == '__main__':
    run_test()
