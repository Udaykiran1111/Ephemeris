"""
Phase 2 Verification Test — Mission Simulation Batch Architecture

Tests:
1. Domain model imports work
2. Parameter space generation produces correct number of variations
3. TerminalOrbit.from_state_vector computes correct orbital elements
4. MissionRequirementCheck correctly evaluates pass/fail
5. SimulationResult scoring produces transparent rankings
"""
import sys
import math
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
from backend.plan.batch_runner import generate_parameter_space, create_batch, get_batch
from backend.plan.models import MissionRequest
from backend.plan.physics import MU, R_EARTH

print("=" * 60)
print("PHASE 2 VERIFICATION TEST")
print("=" * 60)

# Test 1: TerminalOrbit from state vector
print("\n--- Test 1: TerminalOrbit.from_state_vector ---")
# A known circular orbit at ~400km altitude
r_400 = R_EARTH + 400.0
v_circ = math.sqrt(MU / r_400)  # ~7.67 km/s
pos = np.array([r_400, 0.0, 0.0])
vel = np.array([0.0, v_circ, 0.0])
orbit = TerminalOrbit.from_state_vector(pos, vel)
print(f"  Perigee: {orbit.perigee_km:.1f} km (expected ~400)")
print(f"  Apogee:  {orbit.apogee_km:.1f} km (expected ~400)")
print(f"  Ecc:     {orbit.eccentricity:.6f} (expected ~0)")
print(f"  SMA:     {orbit.semi_major_axis_km:.1f} km (expected ~{r_400:.1f})")
print(f"  Inc:     {orbit.inclination_deg:.1f}° (expected ~90°)")  # In XY plane → i=90
assert abs(orbit.perigee_km - 400.0) < 1.0, f"FAIL: perigee={orbit.perigee_km}"
assert abs(orbit.apogee_km - 400.0) < 1.0, f"FAIL: apogee={orbit.apogee_km}"
assert orbit.eccentricity < 0.001, f"FAIL: ecc={orbit.eccentricity}"
print("  [OK] PASS")

# Test 2: Requirement check — met
print("\n--- Test 2: MissionRequirementCheck (met) ---")
req_check = MissionRequirementCheck.evaluate(
    target_alt_km=400.0, target_inc_deg=0.0, orbit=orbit
)
print(f"  Overall met: {req_check.overall_met}")
print(f"  Alt met:     {req_check.altitude_met}")
print(f"  Inc met:     {req_check.inclination_met}")
print(f"  Reason:      {req_check.reason}")
assert req_check.overall_met, f"FAIL: should be met"
print("  [OK] PASS")

# Test 3: Requirement check — not met (altitude mismatch)
print("\n--- Test 3: MissionRequirementCheck (not met — altitude) ---")
req_check_fail = MissionRequirementCheck.evaluate(
    target_alt_km=800.0, target_inc_deg=0.0, orbit=orbit
)
print(f"  Overall met: {req_check_fail.overall_met}")
print(f"  Reason:      {req_check_fail.reason}")
assert not req_check_fail.overall_met, "FAIL: should NOT be met"
print("  [OK] PASS")

# Test 4: SimulationResult scoring — acceptable
print("\n--- Test 4: SimulationResult scoring (acceptable) ---")
result_ok = SimulationResult(
    simulation_id="SIM-TEST-OK",
    parameters=SimulationParameters(
        launch_site_lat=28.5, launch_site_lon=-80.5,
        target_inclination_deg=28.5, vehicle_class="falcon9_leo",
        candidate_launch_time="2026-08-16T12:00:00+00:00",
        pitch_angle_deg=2.5, pitch_exponent=0.45,
    ),
    terminal_orbit=orbit,
    conjunction_summary=ConjunctionSummary(
        total_objects_scanned=1000, conjunctions_found=2,
        min_miss_distance_km=30.0, closest_object_norad=25544,
        closest_object_name="ISS",
        low_risk_count=2,
    ),
    requirement_check=req_check,
)
result_ok.compute_status_and_score()
print(f"  Status:    {result_ok.status.value}")
print(f"  Score:     {result_ok.score}")
print(f"  Rejection: {result_ok.rejection_reason.value}")
assert result_ok.status == SimulationStatus.ACCEPTABLE, f"FAIL: {result_ok.status}"
print("  [OK] PASS")

# Test 5: SimulationResult scoring — rejected (high risk)
print("\n--- Test 5: SimulationResult scoring (rejected — high risk) ---")
result_reject = SimulationResult(
    simulation_id="SIM-TEST-BAD",
    parameters=SimulationParameters(
        launch_site_lat=28.5, launch_site_lon=-80.5,
        target_inclination_deg=28.5, vehicle_class="falcon9_leo",
        candidate_launch_time="2026-08-16T12:00:00+00:00",
        pitch_angle_deg=2.5, pitch_exponent=0.45,
    ),
    terminal_orbit=orbit,
    conjunction_summary=ConjunctionSummary(
        total_objects_scanned=1000, conjunctions_found=1,
        min_miss_distance_km=3.5, closest_object_norad=25544,
        closest_object_name="ISS",
        high_risk_count=1,
    ),
    requirement_check=req_check,
)
result_reject.compute_status_and_score()
print(f"  Status:    {result_reject.status.value}")
print(f"  Rejection: {result_reject.rejection_reason.value}")
print(f"  Detail:    {result_reject.rejection_detail}")
assert result_reject.status == SimulationStatus.REJECTED, f"FAIL: {result_reject.status}"
assert result_reject.rejection_reason == RejectionReason.HIGH_RISK_CONJUNCTION
print("  [OK] PASS")

# Test 6: Parameter space generation
print("\n--- Test 6: Parameter space generation ---")
mission_req = MissionRequest(
    mission_name="EO-SAT Deployment",
    payload_name="EO Satellite",
    payload_mass_kg=1200,
    target_altitude_km=500.0,
    target_inclination_deg=97.4,
    vehicle_class="falcon9_leo",
    launch_site_lat=34.632,
    launch_site_lon=-120.611,
    launch_site_name="Vandenberg SLC-4E",
    candidate_launch_time=datetime(2026, 8, 16, 12, 0, 0, tzinfo=timezone.utc),
    num_simulations=20,
)
params = generate_parameter_space(mission_req)
print(f"  Requested: {mission_req.num_simulations}")
print(f"  Generated: {len(params)}")

# Verify all params differ in at least one dimension
times = set()
for p in params:
    times.add(p.candidate_launch_time)
print(f"  Unique launch times: {len(times)}")
assert len(params) == 20, f"FAIL: expected 20, got {len(params)}"
assert len(times) > 1, "FAIL: all simulations have same launch time"
print("  [OK] PASS")

# Test 7: Batch creation
print("\n--- Test 7: Batch creation ---")
batch_id = create_batch(mission_req)
batch = get_batch(batch_id)
print(f"  Batch ID: {batch_id}")
print(f"  Status:   {batch.status.value}")
print(f"  Total:    {batch.total}")
assert batch_id.startswith("BATCH-"), f"FAIL: bad batch_id format"
assert batch.total == 20
print("  [OK] PASS")

# Test 8: Pydantic schema validation
print("\n--- Test 8: Pydantic schema import/construction ---")
from backend.plan.models import (
    SimulationBatchStatus,
    SimulationResultResponse,
    TerminalOrbitResponse,
    ConjunctionSummaryResponse,
    RequirementCheckResponse,
    BatchResultsResponse,
    TopCandidatesResponse,
    RejectedSimulationsResponse,
)
status_obj = SimulationBatchStatus(
    batch_id=batch_id, mission_name="Test", status="QUEUED",
    total=20, completed=0, valid=0, rejected=0,
)
print(f"  Schema:  {type(status_obj).__name__}")
print(f"  JSON:    {status_obj.model_dump_json()[:80]}...")
print("  [OK] PASS")

print("\n" + "=" * 60)
print("ALL 8 TESTS PASSED — Phase 2 architecture verified")
print("=" * 60)
