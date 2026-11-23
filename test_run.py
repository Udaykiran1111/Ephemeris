import asyncio
from datetime import datetime, timezone
import numpy as np
from backend.plan.physics import REFERENCE_VEHICLES, MultiStageAscentSimulator

def run_test():
    with open('result.txt', 'w') as f:
        # Test 1: PSLV SSO (target 600km)
        veh_pslv = REFERENCE_VEHICLES['pslv_sso']
        sim_pslv = MultiStageAscentSimulator(veh_pslv, target_alt_km=600.0)
        t_pslv = sim_pslv.simulate(28.562, -80.577, 97.4, datetime.now(timezone.utc))

        f.write('=== PSLV SSO (Target 600km) ===\n')
        f.write(f'Duration: {t_pslv.duration_sec:.1f}s\n')
        f.write(f'Final Alt: {t_pslv.final_alt_km:.2f} km\n')
        f.write(f'Final Vel: {t_pslv.final_vel_kms:.3f} km/s\n')
        f.write(f'Perigee: {t_pslv.achievable_perigee_km:.2f} km\n')
        f.write(f'Apogee: {t_pslv.achievable_apogee_km:.2f} km\n')
        hp = t_pslv.achievable_perigee_km
        ha = t_pslv.achievable_apogee_km
        e_pslv = (ha - hp) / (2 * 6371.0 + ha + hp)
        f.write(f'Eccentricity e: {e_pslv:.4f}\n\n')

        f.write('=== PSLV SSO ALTITUDE VS TIME TELEMETRY ===\n')
        f.write('t_sec | Alt (km) | Vel (km/s) | Radial Vel (km/s) | Throttle\n')
        f.write('-'*60 + '\n')
        for p in t_pslv.points[::10]:
            pos = np.array(p.pos_eci)
            vel = np.array(p.vel_eci)
            r = np.linalg.norm(pos)
            v = np.linalg.norm(vel)
            v_r = np.dot(pos, vel) / r
            f.write(f'{p.t_sec:5.1f} | {p.alt_km:8.2f} | {v:10.3f} | {v_r:17.3f}\n')

        last = t_pslv.points[-1]
        pos = np.array(last.pos_eci)
        vel = np.array(last.vel_eci)
        r = np.linalg.norm(pos)
        v = np.linalg.norm(vel)
        v_r = np.dot(pos, vel) / r
        f.write(f'{last.t_sec:5.1f} | {last.alt_km:8.2f} | {v:10.3f} | {v_r:17.3f}\n\n')

        # Test 2: Falcon 9 LEO (target 300km)
        veh_f9 = REFERENCE_VEHICLES['falcon9_leo']
        sim_f9 = MultiStageAscentSimulator(veh_f9, target_alt_km=300.0)
        t_f9 = sim_f9.simulate(28.562, -80.577, 28.5, datetime.now(timezone.utc))

        f.write('=== FALCON 9 LEO (Target 300km) ===\n')
        f.write(f'Duration: {t_f9.duration_sec:.1f}s\n')
        f.write(f'Final Alt: {t_f9.final_alt_km:.2f} km\n')
        f.write(f'Final Vel: {t_f9.final_vel_kms:.3f} km/s\n')
        f.write(f'Perigee: {t_f9.achievable_perigee_km:.2f} km\n')
        f.write(f'Apogee: {t_f9.achievable_apogee_km:.2f} km\n')
        hp9 = t_f9.achievable_perigee_km
        ha9 = t_f9.achievable_apogee_km
        e_f9 = (ha9 - hp9) / (2 * 6371.0 + ha9 + hp9)
        f.write(f'Eccentricity e: {e_f9:.4f}\n')

if __name__ == '__main__':
    run_test()
