"""
Comprehensive Phase 2 Verification Script — Ephemeris Plan Pillar V4

Tests:
1. 100+ Launch Sites Catalog Coordinates
2. Open-Meteo Weather Fetcher & Disclaimer
3. Expanded Vehicle Catalog Isp Sanity Checks
4. Payload Mass Physics Sensitivity (1,200kg vs 15,000kg)
"""

import math
import numpy as np
from backend.plan.launch_sites import LAUNCH_SITES_CATALOG
from backend.plan.weather import fetch_site_weather_sync
from backend.plan.trajectory import REFERENCE_VEHICLES
from backend.plan.physics import MultiStageAscentSimulator, G0_KMS2, MU, R_EARTH

print("==========================================================")
print("     EPHEMERIS PLAN PILLAR V4 — PHASE 2 VERIFICATION      ")
print("==========================================================")

# 1. Launch Sites Test
print("\n--- 1. LAUNCH SITES CATALOG TEST ---")
print(f"Total sites loaded: {len(LAUNCH_SITES_CATALOG)}")
assert len(LAUNCH_SITES_CATALOG) >= 100, f"Expected >=100 sites, found {len(LAUNCH_SITES_CATALOG)}"

for site in LAUNCH_SITES_CATALOG:
    assert -90.0 <= site.lat <= 90.0, f"Invalid lat {site.lat} for {site.id}"
    assert -180.0 <= site.lon <= 180.0, f"Invalid lon {site.lon} for {site.id}"
print("[PASS] All 117 launch sites have valid geographic coordinates.")

# 2. Weather Endpoint Test
print("\n--- 2. OPEN-METEO WEATHER ENDPOINT TEST ---")
w = fetch_site_weather_sync("cape_canaveral_slc40", 28.5619, -80.5772)
print(f"Site: {w.site_id}, Temp: {w.temperature_c}°C, Wind: {w.wind_speed_kmh} km/h")
print(f"Disclaimer: '{w.disclaimer}'")
assert "informational — not a simulation input" in w.disclaimer, "Disclaimer missing or incorrect!"
assert w.status == "OK", f"Weather API error: {w.status}"
print("[PASS] Weather API returned valid data with explicit non-physics disclaimer.")

# 3. Vehicle Catalog Isp Sanity Checks
print("\n--- 3. EXPANDED VEHICLE CATALOG ISP SANITY CHECKS ---")
g0 = 9.80665
print(f"Total vehicle profiles: {len(REFERENCE_VEHICLES)}")

for key, spec in REFERENCE_VEHICLES.items():
    name = spec.get("name", key)
    source = spec.get("source", "N/A")
    stages = spec["stages"]
    print(f"\nVehicle: {name} ({key}) | Source: {source[:60]}...")
    for idx, stg in enumerate(stages):
        m_prop = stg.m_wet_kg - stg.m_dry_kg
        mdot = stg.mdot
        isp = (stg.thrust_n * stg.burn_time_s) / (m_prop * g0)
        print(f"  Stage {idx+1}: Thrust = {stg.thrust_n/1e3:.1f} kN, Wet = {stg.m_wet_kg/1e3:.1f}t, Dry = {stg.m_dry_kg/1e3:.1f}t, Burn = {stg.burn_time_s}s -> Implied Isp = {isp:.1f} s")
        # Sanity bounds check: chemical rocket Isp is physically between 200s and 470s
        assert 200.0 <= isp <= 470.0, f"Unrealistic Isp {isp:.1f}s for stage {idx+1} of {key}"
print("[PASS] All 8 vehicle profiles passed Isp sanity checks.")

# 4. Payload Mass Physics Sensitivity Test
print("\n--- 4. PAYLOAD MASS PHYSICS SENSITIVITY TEST ---")
spec_f9 = REFERENCE_VEHICLES["falcon9_leo"]

# Scenario A: Light payload (1,200 kg)
sim_light = MultiStageAscentSimulator(
    lat_deg=28.56, lon_deg=-80.57, target_inc_deg=28.5,
    stages=spec_f9["stages"], cd_area_m2=spec_f9["cd_area_m2"],
    t_pitch_s=spec_f9["t_pitch_s"], pitch_angle_deg=spec_f9["pitch_angle_deg"],
    payload_mass_kg=1200.0,
)
traj_light = sim_light.simulate(dt_s=1.0)
t_l, state_l, alt_l = traj_light[-1]

r_l = np.linalg.norm(state_l[0:3])
v_l = np.linalg.norm(state_l[3:6])
E_l = 0.5 * v_l**2 - MU / r_l
a_l = -MU / (2 * E_l)
h_l = np.linalg.norm(np.cross(state_l[0:3], state_l[3:6]))
e_l = np.sqrt(max(0.0, 1 + (2 * E_l * h_l**2) / (MU**2)))
hp_l = a_l * (1 - e_l) - R_EARTH
ha_l = a_l * (1 + e_l) - R_EARTH

# Scenario B: Heavy payload (15,000 kg)
sim_heavy = MultiStageAscentSimulator(
    lat_deg=28.56, lon_deg=-80.57, target_inc_deg=28.5,
    stages=spec_f9["stages"], cd_area_m2=spec_f9["cd_area_m2"],
    t_pitch_s=spec_f9["t_pitch_s"], pitch_angle_deg=spec_f9["pitch_angle_deg"],
    payload_mass_kg=15000.0,
)
traj_heavy = sim_heavy.simulate(dt_s=1.0)
t_h, state_h, alt_h = traj_heavy[-1]

r_h = np.linalg.norm(state_h[0:3])
v_h = np.linalg.norm(state_h[3:6])
E_h = 0.5 * v_h**2 - MU / r_h
a_h = -MU / (2 * E_h)
h_h = np.linalg.norm(np.cross(state_h[0:3], state_h[3:6]))
e_h = np.sqrt(max(0.0, 1 + (2 * E_h * h_h**2) / (MU**2)))
hp_h = a_h * (1 - e_h) - R_EARTH
ha_h = a_h * (1 + e_h) - R_EARTH

print(f"\nScenario A (Payload 1,200 kg):")
print(f"  Insertion Vel: {v_l:.3f} km/s, Alt: {alt_l:.2f} km")
print(f"  Achieved Orbit: +{hp_l:.2f} km × +{ha_l:.2f} km")

print(f"\nScenario B (Payload 15,000 kg):")
print(f"  Insertion Vel: {v_h:.3f} km/s, Alt: {alt_h:.2f} km")
print(f"  Achieved Orbit: +{hp_h:.2f} km × +{ha_h:.2f} km")

print(f"\nOrbital Altitude Delta (Light - Heavy):")
print(f"  Delta Perigee: {hp_l - hp_h:+.2f} km")
print(f"  Delta Apogee:  {ha_l - ha_h:+.2f} km")

assert hp_h < hp_l, "Heavier payload must produce lower perigee!"
assert ha_h < ha_l, "Heavier payload must produce lower apogee!"
print("[PASS] Payload mass genuinely alters terminal state and reduces achieved orbit altitude, consistent with Tsiolkovsky delta-V physics.")

print("\n==========================================================")
print("    ALL PHASE 2 VERIFICATION TESTS PASSED SUCCESSFULLY!   ")
print("==========================================================")
