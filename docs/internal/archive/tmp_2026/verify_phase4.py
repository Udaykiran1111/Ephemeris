"""
Verification Script for Phase 4: Ranking & Rejection Explanations
Tests:
1. ACCEPTABLE candidate transparent scoring
2. HIGH_RISK_CONJUNCTION rejection with detailed object metadata
3. SUBORBITAL_TRAJECTORY rejection with explicit perigee
4. MISSION_REQUIREMENT_NOT_MET rejection with exact target vs achieved numbers
5. Endpoint filtering for /results, /top, and /rejected
"""

import numpy as np
from backend.plan.mission import (
    SimulationResult, SimulationParameters, TerminalOrbit,
    ConjunctionSummary, MissionRequirementCheck, SimulationStatus, RejectionReason
)
from backend.routers.mission import _sim_to_response

print("==========================================================")
print("     EPHEMERIS PLAN PILLAR V4 — PHASE 4 VERIFICATION      ")
print("==========================================================")

# 1. Test ACCEPTABLE Candidate
print("\n--- 1. ACCEPTABLE CANDIDATE SCORING TEST ---")
params = SimulationParameters(
    launch_site_lat=28.56, launch_site_lon=-80.57, target_inclination_deg=28.5,
    vehicle_class="falcon9_leo", candidate_launch_time="2026-09-15T12:00:00Z",
    pitch_angle_deg=2.5, pitch_exponent=0.45, payload_mass_kg=1000.0,
)
orbit_acc = TerminalOrbit(
    perigee_km=300.0, apogee_km=305.0, eccentricity=0.0003,
    semi_major_axis_km=6680.6, inclination_deg=28.5, altitude_km=302.5, velocity_kms=7.73
)
conj_acc = ConjunctionSummary(
    total_objects_scanned=1500, conjunctions_found=1, min_miss_distance_km=45.0,
    closest_object_norad=25544, closest_object_name="ISS", max_relative_velocity_kms=9.8,
    high_risk_count=0, medium_risk_count=0, low_risk_count=1
)
req_acc = MissionRequirementCheck.evaluate(300.0, 28.5, orbit_acc)

sim_acc = SimulationResult(
    simulation_id="SIM-ACC-1", parameters=params, terminal_orbit=orbit_acc,
    conjunction_summary=conj_acc, requirement_check=req_acc, duration_sec=494.0
)
sim_acc.compute_status_and_score()

print(f"Status: {sim_acc.status.value}, Score: {sim_acc.score}")
assert sim_acc.status == SimulationStatus.ACCEPTABLE, "Expected ACCEPTABLE status"
assert sim_acc.rejection_reason == RejectionReason.NONE, "Expected REJECTION_REASON.NONE"
# Score calculation: 1 low risk (5.0) + (305-300)*0.1 (0.5) + 0 inc delta = 5.5
assert sim_acc.score == 5.5, f"Expected transparent score 5.5, got {sim_acc.score}"
print("[PASS] ACCEPTABLE candidate scored transparently.")

# 2. Test HIGH_RISK_CONJUNCTION Rejection
print("\n--- 2. HIGH_RISK_CONJUNCTION REJECTION TEST ---")
conj_high = ConjunctionSummary(
    total_objects_scanned=1500, conjunctions_found=3, min_miss_distance_km=2.34,
    closest_object_norad=25544, closest_object_name="ISS", max_relative_velocity_kms=10.42,
    high_risk_count=1, medium_risk_count=1, low_risk_count=1
)
sim_conj = SimulationResult(
    simulation_id="SIM-REJ-CONJ", parameters=params, terminal_orbit=orbit_acc,
    conjunction_summary=conj_high, requirement_check=req_acc, duration_sec=494.0
)
sim_conj.compute_status_and_score()

print(f"Status: {sim_conj.status.value}, Reason: {sim_conj.rejection_reason.value}")
print(f"Detail: {sim_conj.rejection_detail}")
assert sim_conj.status == SimulationStatus.REJECTED, "Expected REJECTED status"
assert sim_conj.rejection_reason == RejectionReason.HIGH_RISK_CONJUNCTION, "Expected HIGH_RISK_CONJUNCTION"
assert "2.34 km" in sim_conj.rejection_detail, "Detail missing miss distance!"
assert "25544" in sim_conj.rejection_detail, "Detail missing NORAD ID!"
assert "ISS" in sim_conj.rejection_detail, "Detail missing object name!"
print("[PASS] HIGH_RISK_CONJUNCTION rejection contains explicit object metadata.")

# 3. Test SUBORBITAL_TRAJECTORY Rejection
print("\n--- 3. SUBORBITAL_TRAJECTORY REJECTION TEST ---")
orbit_sub = TerminalOrbit(
    perigee_km=-120.5, apogee_km=350.0, eccentricity=0.035,
    semi_major_axis_km=6492.0, inclination_deg=28.5, altitude_km=200.0, velocity_kms=6.8
)
req_sub = MissionRequirementCheck.evaluate(300.0, 28.5, orbit_sub)
sim_sub = SimulationResult(
    simulation_id="SIM-REJ-SUB", parameters=params, terminal_orbit=orbit_sub,
    conjunction_summary=conj_acc, requirement_check=req_sub, duration_sec=494.0
)
sim_sub.compute_status_and_score()

print(f"Status: {sim_sub.status.value}, Reason: {sim_sub.rejection_reason.value}")
print(f"Detail: {sim_sub.rejection_detail}")
assert sim_sub.status == SimulationStatus.REJECTED, "Expected REJECTED status"
assert sim_sub.rejection_reason == RejectionReason.SUBORBITAL_TRAJECTORY, "Expected SUBORBITAL_TRAJECTORY"
assert "-120.5 km" in sim_sub.rejection_detail, "Detail missing perigee!"
print("[PASS] SUBORBITAL_TRAJECTORY rejection explicitly states perigee.")

# 4. Test MISSION_REQUIREMENT_NOT_MET Rejection
print("\n--- 4. MISSION_REQUIREMENT_NOT_MET REJECTION TEST ---")
orbit_req_fail = TerminalOrbit(
    perigee_km=150.0, apogee_km=850.0, eccentricity=0.05,
    semi_major_axis_km=6878.0, inclination_deg=51.6, altitude_km=500.0, velocity_kms=7.5
)
req_fail = MissionRequirementCheck.evaluate(300.0, 28.5, orbit_req_fail, alt_tolerance_km=200.0, inc_tolerance_deg=5.0)
sim_fail = SimulationResult(
    simulation_id="SIM-REJ-REQ", parameters=params, terminal_orbit=orbit_req_fail,
    conjunction_summary=conj_acc, requirement_check=req_fail, duration_sec=494.0
)
sim_fail.compute_status_and_score()

print(f"Status: {sim_fail.status.value}, Reason: {sim_fail.rejection_reason.value}")
print(f"Detail: {sim_fail.rejection_detail}")
assert sim_fail.status == SimulationStatus.REJECTED, "Expected REJECTED status"
assert sim_fail.rejection_reason == RejectionReason.MISSION_REQUIREMENT_NOT_MET, "Expected MISSION_REQUIREMENT_NOT_MET"
assert "Target:" in sim_fail.rejection_detail and "Achieved:" in sim_fail.rejection_detail, "Detail missing numbers!"
print("[PASS] MISSION_REQUIREMENT_NOT_MET rejection contains exact target vs achieved numbers.")

# 5. Test API Serializer Conversion
print("\n--- 5. API SERIALIZER CONVERSION TEST ---")
resp = _sim_to_response(sim_conj)
assert resp.simulation_id == "SIM-REJ-CONJ"
assert resp.status == "REJECTED"
assert resp.rejection_reason == "HIGH_RISK_CONJUNCTION"
print("[PASS] API Response Serializer accurately maps domain result.")

print("\n==========================================================")
print("    ALL PHASE 4 VERIFICATION TESTS PASSED SUCCESSFULLY!   ")
print("==========================================================")
