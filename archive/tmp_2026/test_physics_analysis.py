"""
Test physically justified Stage 2 Vacuum Guidance & MECO timing
"""
import math
import numpy as np
from backend.plan.physics import (
    MultiStageAscentSimulator, StageConfig, R_EARTH, G0_KMS2,
    lat_lon_to_eci, gravity_acceleration, atmospheric_density, compute_local_frame, compute_launch_azimuth
)

class RefinedAscentSimulator(MultiStageAscentSimulator):
    def state_derivatives(self, t: float, state: np.ndarray) -> np.ndarray:
        pos = state[0:3]
        vel = state[3:6]
        mass = state[6]

        r = np.linalg.norm(pos)
        v = np.linalg.norm(vel)
        alt_km = max(r - R_EARTH, 0.0)

        # 1. Gravity acceleration
        a_g = gravity_acceleration(pos)

        # 2. Atmospheric drag acceleration
        a_d = np.zeros(3)
        if alt_km <= 100.0 and v > 1e-3:
            rho = atmospheric_density(alt_km)
            area_km2 = self.cd_area_m2 * 1e-6
            drag_mag = 0.5 * rho * (v * v) * area_km2 / max(mass, 1.0)
            a_d = -drag_mag * (vel / v)

        # 3. Thrust acceleration direction
        a_t = np.zeros(3)
        stage, t_stage = self.get_current_stage(t)
        dm_dt = 0.0

        if stage is not None:
            raw_thrust_kms2 = (stage.thrust_n / 1000.0) / max(mass, 1.0)
            max_thrust_kms2 = stage.max_g * G0_KMS2
            thrust_mag_kms2 = min(raw_thrust_kms2, max_thrust_kms2)
            
            throttle_ratio = thrust_mag_kms2 / max(raw_thrust_kms2, 1e-6)
            dm_dt = -stage.mdot * throttle_ratio

            east, north, up, horiz_dir = compute_local_frame(pos, self.azimuth_rad)

            # Check if Stage 1 or Stage 2
            t_s1 = self.stages[0].burn_time_s
            if t <= t_s1:
                # Stage 1 Atmospheric Ascent
                if t < self.t_pitch_s:
                    thrust_dir = up
                elif t < self.t_pitch_s + 10.0:
                    pitch_rad = math.radians(self.pitch_angle_deg) * ((t - self.t_pitch_s) / 10.0)
                    thrust_dir = math.cos(pitch_rad) * up + math.sin(pitch_rad) * horiz_dir
                    thrust_dir /= np.linalg.norm(thrust_dir)
                else:
                    progress_s1 = (t - self.t_pitch_s) / (t_s1 - self.t_pitch_s)
                    # Pitch from pitch_angle_deg to ~55 degrees from vertical (35 deg above horizon) at MECO
                    pitch_angle = math.radians(self.pitch_angle_deg + (55.0 - self.pitch_angle_deg) * (progress_s1 ** 0.45))
                    thrust_dir = math.cos(pitch_angle) * up + math.sin(pitch_angle) * horiz_dir
                    thrust_dir /= np.linalg.norm(thrust_dir)
            else:
                # Stage 2 Vacuum Guidance
                t_s2_elapsed = t - t_s1
                t_s2_total = self.stages[1].burn_time_s
                progress_s2 = min(1.0, t_s2_elapsed / max(t_s2_total, 1.0))
                
                # Elevation angle above local horizon decreases smoothly from ~35 deg down to ~6 deg
                elev_angle_deg = 35.0 * (1.0 - 0.83 * (progress_s2 ** 0.55))
                pitch_from_up = math.radians(90.0 - elev_angle_deg)
                thrust_dir = math.cos(pitch_from_up) * up + math.sin(pitch_from_up) * horiz_dir
                thrust_dir /= np.linalg.norm(thrust_dir)

            a_t = thrust_mag_kms2 * thrust_dir

        a_total = a_g + a_d + a_t
        return np.array([vel[0], vel[1], vel[2], a_total[0], a_total[1], a_total[2], dm_dt])


def evaluate_refinement():
    print("=== REFINED STAGE 2 GUIDANCE & PAYLOAD MASS BUDGET TEST ===")
    # Realistic Falcon 9 LEO Launch Configuration:
    # Stage 1: propellant ~411,000 kg, dry mass ~22,200 kg, burn time 154s
    stage1 = StageConfig(thrust_n=7_607_000.0, m_wet_kg=433_200.0, m_dry_kg=22_200.0, burn_time_s=154.0, max_g=4.0)
    # Stage 2 + Payload (15,500 kg Starlink batch):
    # Stage 2 wet mass (111,500 kg) + payload (15,500 kg) = 127,000 kg total wet mass
    # Stage 2 dry mass (4,000 kg) + payload (15,500 kg) + reserve prop (3,500 kg) = 23,000 kg final mass at SECO-1
    stage2 = StageConfig(thrust_n=981_000.0, m_wet_kg=127_000.0, m_dry_kg=19_500.0, burn_time_s=340.0, max_g=3.5)

    sim = RefinedAscentSimulator(
        lat_deg=28.5, lon_deg=-80.5, target_inc_deg=28.5,
        stages=[stage1, stage2], cd_area_m2=10.5, t_pitch_s=12.0, pitch_angle_deg=2.5, pitch_exponent=0.45
    )
    traj = sim.simulate(dt_s=1.0)

    t_meco, state_meco, alt_meco = traj[154]
    vel_meco = np.linalg.norm(state_meco[3:6])

    t_seco, state_seco, alt_seco = traj[-1]
    vel_seco = np.linalg.norm(state_seco[3:6])

    print(f"MECO (t={t_meco}s): Altitude = {alt_meco:.2f} km, Velocity = {vel_meco:.3f} km/s")
    print(f"SECO (t={t_seco}s): Altitude = {alt_seco:.2f} km, Velocity = {vel_seco:.3f} km/s")

if __name__ == "__main__":
    evaluate_refinement()
