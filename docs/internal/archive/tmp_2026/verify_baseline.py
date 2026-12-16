import math
import numpy as np
from backend.plan.physics import MultiStageAscentSimulator, StageConfig, R_EARTH, MU

stage1 = StageConfig(thrust_n=7_607_000.0, m_wet_kg=433_200.0, m_dry_kg=22_200.0, burn_time_s=154.0, max_g=4.0)
stage2 = StageConfig(thrust_n=981_000.0, m_wet_kg=127_000.0, m_dry_kg=19_500.0, burn_time_s=340.0, max_g=3.5)

sim = MultiStageAscentSimulator(lat_deg=28.5, lon_deg=-80.5, target_inc_deg=28.5, stages=[stage1, stage2])
traj = sim.simulate(dt_s=1.0)

final_t, final_state, final_alt = traj[-1]
pos = final_state[0:3]
vel = final_state[3:6]
r = np.linalg.norm(pos)
v = np.linalg.norm(vel)
h = np.cross(pos, vel)
h_mag = np.linalg.norm(h)
E = 0.5 * v**2 - MU / r
a = -MU / (2 * E)
e = np.sqrt(max(0.0, 1 + (2 * E * h_mag**2) / (MU**2)))
hp = a * (1 - e) - R_EARTH
ha = a * (1 + e) - R_EARTH

print(f"BASELINE ORBIT VERIFICATION:")
print(f"Termination time: t={final_t:.1f}s, altitude={final_alt:.2f}km, velocity={v:.3f}km/s")
print(f"Perigee: {hp:+.2f} km")
print(f"Apogee: {ha:+.2f} km")
