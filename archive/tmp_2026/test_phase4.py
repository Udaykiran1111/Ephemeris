"""
Phase 4 Verification Test — Transparent Ranking & Rejection Reasons

Tests:
1. High-Risk Conjunction Rejection (< 5km miss distance)
2. Suborbital Trajectory Rejection (perigee <= 0 km)
3. Mission Requirement Not Met Rejection (altitude/inclination mismatch)
4. Acceptable Simulation Scoring & Ranking (order by score ascending)
"""
import sys
import numpy as np
from datetime import datetime, timezone

sys.path.insert(0, ".")

from backend.plan.mission import (
    TerminalOrbit,
    SimulationParameters,
    ConjunctionSummary,
    MissionRequirementCheck,
    SimulationResult,
    SimulationStatus,
    RejectionReason,
)
from backend.plan.physics import R_EARTH

print("=" * 60)
print("PHASE 4 VERIFICATION TEST — Ranking & Rejection")
print("=" * 60)

params = SimulationParameters(
    launch_site_lat=28.5, launch_site_lon=-80.5,
    target_inclination_deg=28.5, vehicle_class="falcon9_leo",
    candidate_launch_time="2026-08-16T12:00:00+00:00",
    pitch_angle_deg=2.5, pitch_exponent=0.45,
)

# Test Orbit 1: Valid LEO (perigee 350km, apogee 450km, inc 28.5°)
valid_orbit = TerminalOrbit(
    perigee_km=350.0, apogee_km=450.0, eccentricity=0.007,
    semi_major_axis_km=R_EARTH + 400.0, inclination_deg=28.5,
    altitude_km=400.0, velocity_kms=7.67,
)

# Test Orbit 2: Suborbital (perigee -50km, apogee 200km, inc 28.5°)
suborbital_orbit = TerminalOrbit(
    perigee_km=-50.0, apogee_km=200.0, eccentricity=0.018,
    semi_major_axis_km=R_EARTH + 75.0, inclination_deg=28.5,
    altitude_km=150.0, velocity_kms=7.5,
)

# 1. Test High Risk Conjunction (< 5km miss distance)
sim_high_risk = SimulationResult(
    simulation_id="SIM-HIGH-RISK",
    parameters=params,
    terminal_orbit=valid_orbit,
    conjunction_summary=ConjunctionSummary(
        total_objects_scanned=1000, conjunctions_found=1,
        min_miss_distance_km=2.1, closest_object_norad=25544,
        closest_object_name="ISS", high_risk_count=1,
    ),
    requirement_check=MissionRequirementCheck.evaluate(400.0, 28.5, valid_orbit),
)
sim_high_risk.compute_status_and_score()

assert sim_high_risk.status == SimulationStatus.REJECTED
assert sim_high_risk.rejection_reason == RejectionReason.HIGH_RISK_CONJUNCTION
assert "2.10 km" in sim_high_risk.rejection_detail
assert sim_high_risk.score == 99999.0
print("  [OK] Rejection 1: HIGH_RISK_CONJUNCTION verified")

# 2. Test Suborbital Trajectory
sim_suborbital = SimulationResult(
    simulation_id="SIM-SUBORBITAL",
    parameters=params,
    terminal_orbit=suborbital_orbit,
    conjunction_summary=ConjunctionSummary(),
    requirement_check=MissionRequirementCheck.evaluate(400.0, 28.5, suborbital_orbit),
)
sim_suborbital.compute_status_and_score()

assert sim_suborbital.status == SimulationStatus.REJECTED
assert sim_suborbital.rejection_reason == RejectionReason.SUBORBITAL_TRAJECTORY
assert "suborbital" in sim_suborbital.rejection_detail.lower()
assert sim_suborbital.score == 99998.0
print("  [OK] Rejection 2: SUBORBITAL_TRAJECTORY verified")

# 3. Test Mission Requirement Not Met
sim_req_fail = SimulationResult(
    simulation_id="SIM-REQ-FAIL",
    parameters=params,
    terminal_orbit=valid_orbit,  # Apogee 450km
    conjunction_summary=ConjunctionSummary(),
    requirement_check=MissionRequirementCheck.evaluate(800.0, 28.5, valid_orbit),  # Target 800km
)
sim_req_fail.compute_status_and_score()

assert sim_req_fail.status == SimulationStatus.REJECTED
assert sim_req_fail.rejection_reason == RejectionReason.MISSION_REQUIREMENT_NOT_MET
assert "exceeds" in sim_req_fail.rejection_detail.lower()
assert sim_req_fail.score == 99997.0
print("  [OK] Rejection 3: MISSION_REQUIREMENT_NOT_MET verified")

# 4. Test Acceptable Simulations Ranking (Comparison of 2 valid simulations)
sim_good = SimulationResult(
    simulation_id="SIM-GOOD",
    parameters=params,
    terminal_orbit=valid_orbit,
    conjunction_summary=ConjunctionSummary(
        total_objects_scanned=1000, conjunctions_found=1,
        min_miss_distance_km=45.0, closest_object_norad=12345,
        closest_object_name="DEBRIS", low_risk_count=1,
    ),
    requirement_check=MissionRequirementCheck.evaluate(400.0, 28.5, valid_orbit),
)
sim_good.compute_status_and_score()

sim_best = SimulationResult(
    simulation_id="SIM-BEST",
    parameters=params,
    terminal_orbit=valid_orbit,
    conjunction_summary=ConjunctionSummary(
        total_objects_scanned=1000, conjunctions_found=0,
        min_miss_distance_km=99999.0,
    ),
    requirement_check=MissionRequirementCheck.evaluate(400.0, 28.5, valid_orbit),
)
sim_best.compute_status_and_score()

assert sim_best.status == SimulationStatus.ACCEPTABLE
assert sim_good.status == SimulationStatus.ACCEPTABLE
assert sim_best.score < sim_good.score, f"FAIL: {sim_best.score} should be < {sim_good.score}"
print("  [OK] Ranking: Clear corridor (score 0.0) ranks higher than corridor with low-risk match")

# 5. Sort list of all 5 simulations and check ranking order
sims = [sim_high_risk, sim_suborbital, sim_req_fail, sim_good, sim_best]
sims.sort(key=lambda r: (0 if r.status == SimulationStatus.ACCEPTABLE else 1, r.score))

print("\nFinal Sorted Ranking:")
for i, s in enumerate(sims, 1):
    print(f"  #{i} [{s.simulation_id}] Status: {s.status.value:<10} Score: {s.score:<8.1f} Reason: {s.rejection_reason.value}")

assert sims[0].simulation_id == "SIM-BEST"
assert sims[1].simulation_id == "SIM-GOOD"
assert sims[2].status == SimulationStatus.REJECTED
print("  [OK] Complete ranking & rejection pipeline verified")

print("\n" + "=" * 60)
print("ALL PHASE 4 TESTS PASSED — Ranking & Rejection Verified")
print("=" * 60)
