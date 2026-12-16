import sys
sys.path.insert(0, ".")
from datetime import datetime, timezone
import numpy as np
import math

from backend.plan.models import LaunchPlanRequest
from backend.plan.physics import MultiStageAscentSimulator, MU, R_EARTH
from backend.plan.trajectory import REFERENCE_VEHICLES

def debug_pslv():
    req = LaunchPlanRequest(
        name="Debug PSLV",
        launch_site_lat=13.7199,
        launch_site_lon=80.2304,
        target_apogee_km=600.0,
        target_perigee_km=600.0,
        target_inclination_deg=97.8,
        vehicle_class="pslv_sso",
        candidate_launch_time=datetime(2026, 8, 16, 0, 0, 0, tzinfo=timezone.utc)
    )
    spec = REFERENCE_VEHICLES["pslv_sso"]
    sim = MultiStageAscentSimulator(
        lat_deg=req.launch_site_lat,
        lon_deg=req.launch_site_lon,
        target_inc_deg=req.target_inclination_deg,
        stages=spec["stages"],
        cd_area_m2=spec["cd_area_m2"],
        t_pitch_s=spec["t_pitch_s"],
        pitch_angle_deg=spec["pitch_angle_deg"],
        pitch_exponent=spec["pitch_exponent"]
    )
    raw_traj = sim.simulate(dt_s=1.0)
    
    print("=== PSLV-SSO TELEMETRY DEBUG ===")
    for idx, (t, state, alt) in enumerate(raw_traj):
        if idx % 30 == 0 or idx == len(raw_traj) - 1:
            pos = state[0:3]
            vel = state[3:6]
            r = np.linalg.norm(pos)
            v = np.linalg.norm(vel)
            v_circ = math.sqrt(MU / max(r, 1.0))
            v_r = np.dot(pos, vel) / max(r, 1.0)
            v_t = math.sqrt(max(0.0, v*v - v_r*v_r))
            print(f"t={t:4.0f}s | alt={alt:6.1f}km | v={v:6.3f}km/s | v_circ={v_circ:6.3f}km/s | v_r={v_r:6.3f}km/s | v_t={v_t:6.3f}km/s | mass={state[6]:7.1f}kg")

if __name__ == "__main__":
    debug_pslv()
