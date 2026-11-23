import sys
sys.path.insert(0, ".")
import math
import numpy as np

from backend.plan.physics import MultiStageAscentSimulator, StageConfig, R_EARTH, MU, lat_lon_to_eci, gravity_acceleration, atmospheric_density, compute_local_frame, G0_KMS2
from backend.plan.trajectory import REFERENCE_VEHICLES

class FixedAscentSimulator(MultiStageAscentSimulator):
    def simulate(self, dt_s: float = 1.0) -> list[tuple[float, np.ndarray, float]]:
        pos0, vel0 = lat_lon_to_eci(self.lat_deg, self.lon_deg, 0.0)
        total_wet_mass = sum(s.m_wet_kg for s in self.stages)
        state = np.array([pos0[0], pos0[1], pos0[2], vel0[0], vel0[1], vel0[2], total_wet_mass], dtype=float)

        t = 0.0
        trajectory = []
        current_stage_idx = 0
        
        # Calculate dry mass thresholds after each stage
        # Stage 0 dry mass threshold = (Stage 0 dry mass) + (Stage 1 wet mass)
        # Stage 1 dry mass threshold = Stage 1 dry mass
        stage_dry_masses = []
        running_dry = sum(s.m_dry_kg for s in self.stages)
        for i in range(len(self.stages)):
            if i > 0:
                running_dry += (self.stages[i].m_wet_kg - self.stages[i].m_dry_kg)
            # Actually, stage 0 propellant = m_wet - m_dry
            # Remaining mass after Stage 0 propellant burn = total_wet_mass - (s0.m_wet - s0.m_dry) - s0.m_dry = s1.m_wet
            pass

        s0_prop = self.stages[0].m_wet_kg - self.stages[0].m_dry_kg
        s1_prop = self.stages[1].m_wet_kg - self.stages[1].m_dry_kg if len(self.stages) > 1 else 0
        
        target_stage0_end_mass = total_wet_mass - s0_prop - self.stages[0].m_dry_kg # = s1.m_wet
        target_final_mass = self.stages[-1].m_dry_kg

        s0_burned = False

        while True:
            # Check stage 1 separation
            if not s0_burned and state[6] <= target_stage0_end_mass + self.stages[0].m_dry_kg:
                state[6] -= self.stages[0].m_dry_kg # drop S1 dry mass
                current_stage_idx = 1
                s0_burned = True

            alt_km = np.linalg.norm(state[0:3]) - R_EARTH
            trajectory.append((t, state.copy(), alt_km))

            # Stop when final stage propellant is fully exhausted
            if s0_burned and state[6] <= target_final_mass + 0.1:
                break

            k1 = self.state_derivatives(t, state)
            k2 = self.state_derivatives(t + 0.5 * dt_s, state + 0.5 * dt_s * k1)
            k3 = self.state_derivatives(t + 0.5 * dt_s, state + 0.5 * dt_s * k2)
            k4 = self.state_derivatives(t + dt_s, state + dt_s * k3)

            state += (dt_s / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            t += dt_s

            if t > 1000:
                break

        return trajectory

spec = REFERENCE_VEHICLES["falcon9_leo"]
sim = FixedAscentSimulator(
    lat_deg=28.5721,
    lon_deg=-80.6480,
    target_inc_deg=28.5,
    stages=spec["stages"],
    cd_area_m2=spec["cd_area_m2"],
    t_pitch_s=spec["t_pitch_s"],
    pitch_angle_deg=spec["pitch_angle_deg"],
    pitch_exponent=spec["pitch_exponent"]
)

traj = sim.simulate(dt_s=1.0)
t_end, state_end, alt_end = traj[-1]

r_vec = state_end[0:3]
v_vec = state_end[3:6]
m_end = state_end[6]

r_mag = np.linalg.norm(r_vec)
v_mag = np.linalg.norm(v_vec)

eps = (v_mag**2)/2.0 - MU/r_mag
a = -MU / (2.0 * eps)
e_vec = (1.0 / MU) * ((v_mag**2 - MU/r_mag)*r_vec - np.dot(r_vec, v_vec)*v_vec)
e = np.linalg.norm(e_vec)

perigee_alt = a * (1 - e) - R_EARTH
apogee_alt = a * (1 + e) - R_EARTH

print("=== PROPELLANT EXHAUSTION SIMULATION ===")
print(f"Final Time: {t_end:.1f} s")
print(f"Final Mass: {m_end:.1f} kg")
print(f"Final Alt: {alt_end:.2f} km")
print(f"Final Vel: {v_mag:.4f} km/s")
print(f"Eps: {eps:.4f}")
print(f"Semi-major axis a: {a:.2f} km")
print(f"Eccentricity e: {e:.4f}")
print(f"Perigee Alt: {perigee_alt:.2f} km")
print(f"Apogee Alt: {apogee_alt:.2f} km")
