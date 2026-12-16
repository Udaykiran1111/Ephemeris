import sys
sys.path.insert(0, ".")
import math
import numpy as np

from backend.plan.physics import MultiStageAscentSimulator, StageConfig, R_EARTH, MU, lat_lon_to_eci, gravity_acceleration, atmospheric_density, compute_local_frame, G0_KMS2
from backend.plan.trajectory import REFERENCE_VEHICLES

class OptimizedAscentSimulator(MultiStageAscentSimulator):
    def simulate(self, dt_s: float = 1.0) -> list[tuple[float, np.ndarray, float]]:
        pos0, vel0 = lat_lon_to_eci(self.lat_deg, self.lon_deg, 0.0)
        total_wet_mass = sum(s.m_wet_kg for s in self.stages)
        state = np.array([pos0[0], pos0[1], pos0[2], vel0[0], vel0[1], vel0[2], total_wet_mass], dtype=float)

        t = 0.0
        trajectory = []
        current_stage_idx = 0
        stage_propellant_remaining = [s.m_wet_kg - s.m_dry_kg for s in self.stages]

        while True:
            # Stage separation when current stage propellant is exhausted
            if current_stage_idx < len(self.stages) - 1 and stage_propellant_remaining[current_stage_idx] <= 0:
                spent_stage = self.stages[current_stage_idx]
                state[6] -= spent_stage.m_dry_kg  # drop dry mass
                current_stage_idx += 1

            alt_km = np.linalg.norm(state[0:3]) - R_EARTH
            trajectory.append((t, state.copy(), alt_km))

            # Stop when final stage propellant is exhausted
            if current_stage_idx == len(self.stages) - 1 and stage_propellant_remaining[current_stage_idx] <= 0:
                break

            # Compute state derivatives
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
                area_km2 = self.cd_area_m2 * 1e-6
                drag_mag = 0.5 * rho * (v * v) * area_km2 / max(mass, 1.0)
                a_d = -drag_mag * (vel / v)

            a_t = np.zeros(3)
            stage = self.stages[current_stage_idx]

            raw_thrust_kms2 = (stage.thrust_n / 1000.0) / max(mass, 1.0)
            max_thrust_kms2 = stage.max_g * G0_KMS2
            thrust_mag_kms2 = min(raw_thrust_kms2, max_thrust_kms2)

            throttle_ratio = thrust_mag_kms2 / max(raw_thrust_kms2, 1e-6)
            dm_dt = stage.mdot * throttle_ratio

            # Decrement stage propellant
            stage_propellant_remaining[current_stage_idx] -= dm_dt * dt_s

            east, north, up, horiz_dir = compute_local_frame(pos, self.azimuth_rad)

            if current_stage_idx == 0:
                t_s1 = self.stages[0].burn_time_s
                if t < self.t_pitch_s:
                    thrust_dir = up
                elif t < self.t_pitch_s + 10.0:
                    pitch_rad = math.radians(self.pitch_angle_deg) * ((t - self.t_pitch_s) / 10.0)
                    thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                    thrust_dir /= np.linalg.norm(thrust_dir)
                else:
                    progress_s1 = (t - self.t_pitch_s) / max(t_s1 - self.t_pitch_s, 1.0)
                    # Pitch down smoothly from pitch_angle_deg to 72 deg (18 deg above horizon)
                    pitch_angle = math.radians(self.pitch_angle_deg + (72.0 - self.pitch_angle_deg) * (progress_s1 ** self.pitch_exponent))
                    thrust_dir = math.cos(pitch_angle) * up + math.sin(pitch_angle) * horiz_dir
                    thrust_dir /= np.linalg.norm(thrust_dir)
            else:
                # Stage 2 Vacuum Guidance: pitch smoothly from 18 deg down to 0 deg (flat insertion)
                total_s2_prop = self.stages[1].m_wet_kg - self.stages[1].m_dry_kg
                rem_s2_prop = max(0.0, stage_propellant_remaining[1])
                progress_s2 = 1.0 - (rem_s2_prop / total_s2_prop)

                elev_angle_deg = 18.0 * (1.0 - (progress_s2 ** 0.8))
                pitch_from_up = math.radians(90.0 - elev_angle_deg)
                thrust_dir = math.cos(pitch_from_up) * up + math.sin(pitch_from_up) * horiz_dir
                thrust_dir /= np.linalg.norm(thrust_dir)

            a_t = thrust_mag_kms2 * thrust_dir
            a_total = a_g + a_d + a_t
            deriv = np.array([vel[0], vel[1], vel[2], a_total[0], a_total[1], a_total[2], -dm_dt])

            state += deriv * dt_s
            t += dt_s

            if t > 1000:
                break

        return trajectory

spec = REFERENCE_VEHICLES["falcon9_leo"]
sim = OptimizedAscentSimulator(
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

print("=== OPTIMIZED SIMULATION RESULTS ===")
print(f"Final Time: {t_end:.1f} s")
print(f"Final Mass: {m_end:.1f} kg")
print(f"Final Alt: {alt_end:.2f} km")
print(f"Final Vel: {v_mag:.4f} km/s")
print(f"Eps: {eps:.4f} km^2/s^2")
print(f"Semi-major axis a: {a:.2f} km")
print(f"Eccentricity e: {e:.4f}")
print(f"Perigee Alt: {perigee_alt:.2f} km")
print(f"Apogee Alt: {apogee_alt:.2f} km")
