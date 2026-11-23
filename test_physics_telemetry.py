import pytest
from datetime import datetime, timezone
import numpy as np
from backend.plan.physics import REFERENCE_VEHICLES, MultiStageAscentSimulator

def test_pslv_sso_telemetry():
    veh_pslv = REFERENCE_VEHICLES['pslv_sso']
    sim_pslv = MultiStageAscentSimulator(veh_pslv, target_alt_km=600.0)
    timeline = sim_pslv.simulate(28.562, -80.577, 97.4, datetime.now(timezone.utc))

    print("\n" + "="*70)
    print("=== LIVE PSLV SSO SIMULATION TELEMETRY ===")
    print(f"Total Ascent Duration : {timeline.duration_sec:.1f} s")
    print(f"Final Insertion Alt   : {timeline.final_alt_km:.2f} km")
    print(f"Final Insertion Vel   : {timeline.final_vel_kms:.3f} km/s")
    print(f"Achieved Perigee Alt  : {timeline.achievable_perigee_km:.2f} km")
    print(f"Achieved Apogee Alt   : {timeline.achievable_apogee_km:.2f} km")
    hp = timeline.achievable_perigee_km
    ha = timeline.achievable_apogee_km
    e = (ha - hp) / (2 * 6371.0 + ha + hp)
    print(f"Orbital Eccentricity e: {e:.4f}")
    print("="*70)
    print("  Time (s) | Alt (km) | Vel (km/s) | Radial Vel v_r (km/s) | Propellant Left (kg)")
    print("-" * 75)
    for p in timeline.points[::20]:
        pos = np.array(p.pos_eci)
        vel = np.array(p.vel_eci)
        r = np.linalg.norm(pos)
        v = np.linalg.norm(vel)
        v_r = np.dot(pos, vel) / r
        print(f"  {p.t_sec:8.1f} | {p.alt_km:8.2f} | {v:10.3f} | {v_r:21.3f}")

    last = timeline.points[-1]
    pos = np.array(last.pos_eci)
    vel = np.array(last.vel_eci)
    r = np.linalg.norm(pos)
    v = np.linalg.norm(vel)
    v_r = np.dot(pos, vel) / r
    print(f"  {last.t_sec:8.1f} | {last.alt_km:8.2f} | {v:10.3f} | {v_r:21.3f}")
    print("="*70 + "\n")
    assert e < 0.05
