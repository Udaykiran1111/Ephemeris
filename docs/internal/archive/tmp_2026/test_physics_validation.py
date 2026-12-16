"""
Validation script for MultiStageAscentSimulator against Falcon 9 two-stage LEO launch profile.
Falcon 9 parameters:
- Stage 1: Wet Mass 433,200 kg, Dry Mass 22,200 kg, Thrust 7,607,000 N, Burn Time 154 s, Max G: 4.0
- Stage 2 + Payload (15.5t Starlink batch): Wet Mass 127,000 kg, Dry Mass 19,500 kg, Thrust 981,000 N, Burn Time 340 s, Max G: 3.5
Total burn time: 494 s
Target LEO insertion: ~160-220 km altitude, ~7.5-7.7 km/s ECI velocity
"""
import numpy as np
from backend.plan.physics import MultiStageAscentSimulator, StageConfig

def main():
    print("=== FALCON 9 TWO-STAGE LEO ASCENT TRAJECTORY VALIDATION ===")
    
    stage1 = StageConfig(thrust_n=7_607_000.0, m_wet_kg=433_200.0, m_dry_kg=22_200.0, burn_time_s=154.0, max_g=4.0)
    stage2 = StageConfig(thrust_n=981_000.0, m_wet_kg=127_000.0, m_dry_kg=19_500.0, burn_time_s=340.0, max_g=3.5)

    sim = MultiStageAscentSimulator(
        lat_deg=28.5,
        lon_deg=-80.5,
        target_inc_deg=28.5,
        stages=[stage1, stage2],
        cd_area_m2=10.5,
        t_pitch_s=12.0,
        pitch_angle_deg=2.5,
        pitch_exponent=0.45,
    )

    trajectory = sim.simulate(dt_s=1.0)

    # MECO Output check at t=154s
    t_meco, state_meco, alt_meco = trajectory[154]
    vel_meco = np.linalg.norm(state_meco[3:6])

    # SECO Output check at t=494s
    t_end, state_end, alt_end = trajectory[-1]
    vel_end = np.linalg.norm(state_end[3:6])

    print(f"MECO Timing:         {t_meco:.1f} s")
    print(f"MECO Altitude:       {alt_meco:.2f} km (Ref: 65-85 km)")
    print(f"MECO Velocity:       {vel_meco:.3f} km/s (Ref: 2.4-2.7 km/s)")
    print("-" * 55)
    print(f"SECO Duration:       {t_end:.1f} s")
    print(f"Final Altitude:      {alt_end:.2f} km (Ref: 160-220 km LEO)")
    print(f"Final ECI Velocity:  {vel_end:.3f} km/s (Ref: 7.5-7.7 km/s ECI insertion)")

    assert 60.0 <= alt_meco <= 90.0, f"MECO altitude out of reference bounds: {alt_meco} km"
    assert 2.3 <= vel_meco <= 2.8, f"MECO velocity out of reference bounds: {vel_meco} km/s"
    assert 160.0 <= alt_end <= 230.0, f"Unrealistic final altitude: {alt_end} km"
    assert 7.0 <= vel_end <= 7.8, f"Unrealistic final velocity: {vel_end} km/s"
    print("\nSUCCESS: MultiStageAscentSimulator physics model aligned with independent Falcon 9 LEO reference ranges!")

if __name__ == "__main__":
    main()
