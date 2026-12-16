import sys
sys.path.insert(0, ".")
from datetime import datetime, timezone
import numpy as np

from backend.plan.models import LaunchPlanRequest
from backend.plan.physics import MultiStageAscentSimulator, MU, R_EARTH
from backend.plan.trajectory import build_trajectory, REFERENCE_VEHICLES

def compute_orbital_elements(pos_eci, vel_eci):
    r_vec = np.array(pos_eci, dtype=float)
    v_vec = np.array(vel_eci, dtype=float)
    r = np.linalg.norm(r_vec)
    v = np.linalg.norm(v_vec)
    
    # Specific energy epsilon
    eps = 0.5 * (v * v) - MU / r
    a = -MU / (2.0 * eps)
    
    # Specific angular momentum vector h = r x v
    h_vec = np.cross(r_vec, v_vec)
    h = np.linalg.norm(h_vec)
    
    # Eccentricity vector e_vec
    e_vec = (1.0 / MU) * ((v * v - MU / r) * r_vec - np.dot(r_vec, v_vec) * v_vec)
    e = float(np.linalg.norm(e_vec))
    
    r_p = a * (1.0 - e)
    r_a = a * (1.0 + e)
    
    perigee_alt_km = r_p - R_EARTH
    apogee_alt_km = r_a - R_EARTH
    
    return a, e, perigee_alt_km, apogee_alt_km

def run_pslv_test():
    req_pslv = LaunchPlanRequest(
        name="Satish Dhawan PSLV-SSO Test",
        launch_site_lat=13.7199,
        launch_site_lon=80.2304,
        target_apogee_km=600.0,
        target_perigee_km=600.0,
        target_inclination_deg=97.8,
        vehicle_class="pslv_sso",
        candidate_launch_time=datetime(2026, 8, 16, 0, 0, 0, tzinfo=timezone.utc)
    )

    timeline_pslv = build_trajectory(req_pslv)
    last_p = timeline_pslv.points[-1]
    a_p, e_p, rp_p, ra_p = compute_orbital_elements(last_p.pos_eci, last_p.vel_eci)

    print("=== PSLV-SSO 4-STAGE ASCENT RUN VERIFICATION ===")
    print(f"Vehicle Class: {timeline_pslv.vehicle_class}")
    print(f"Total Duration: {timeline_pslv.duration_sec:.1f} s")
    print(f"Final Insertion Alt: {timeline_pslv.final_alt_km:.2f} km")
    print(f"Final Insertion Vel: {timeline_pslv.final_vel_kms:.3f} km/s")
    print(f"Achieved Perigee: {rp_p:.2f} km")
    print(f"Achieved Apogee: {ra_p:.2f} km")
    print(f"Insertion Eccentricity (e): {e_p:.4f}\n")

    req_f9 = LaunchPlanRequest(
        name="Cape Canaveral Falcon 9 LEO Re-validation",
        launch_site_lat=28.5721,
        launch_site_lon=-80.6480,
        target_apogee_km=300.0,
        target_perigee_km=200.0,
        target_inclination_deg=28.5,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime(2026, 8, 16, 0, 0, 0, tzinfo=timezone.utc)
    )
    timeline_f9 = build_trajectory(req_f9)
    last_f9 = timeline_f9.points[-1]
    a_f9, e_f9, rp_f9, ra_f9 = compute_orbital_elements(last_f9.pos_eci, last_f9.vel_eci)

    print("=== FALCON 9 LEO RE-VALIDATION RUN ===")
    print(f"Vehicle Class: {timeline_f9.vehicle_class}")
    print(f"Total Duration: {timeline_f9.duration_sec:.1f} s ({timeline_f9.duration_sec/60.0:.2f} min)")
    print(f"Final Insertion Alt: {timeline_f9.final_alt_km:.2f} km")
    print(f"Final Insertion Vel: {timeline_f9.final_vel_kms:.3f} km/s")
    print(f"Achieved Perigee: {rp_f9:.2f} km")
    print(f"Achieved Apogee: {ra_f9:.2f} km")
    print(f"Insertion Eccentricity (e): {e_f9:.4f}")

if __name__ == "__main__":
    run_pslv_test()
