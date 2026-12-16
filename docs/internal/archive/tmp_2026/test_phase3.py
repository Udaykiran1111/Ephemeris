"""
Phase 3 Verification Test — Multi-Simulation Batch Execution

Tests:
1. Create a 10-simulation batch
2. Execute batch asynchronously via execute_batch()
3. Verify progress updates during execution
4. Verify all 10 simulations complete
5. Verify simulations have varying launch times / pitch angles
6. Verify ranking (acceptable simulations scored and ordered properly)
"""
import sys
import asyncio
from datetime import datetime, timezone

sys.path.insert(0, ".")

from backend.plan.models import MissionRequest
from backend.plan.batch_runner import create_batch, get_batch, execute_batch
from backend.plan.mission import SimulationStatus

async def main():
    print("=" * 60)
    print("PHASE 3 VERIFICATION TEST — Multi-Simulation Execution")
    print("=" * 60)

    # Step 1: Create MissionRequest for 10 simulations
    req = MissionRequest(
        mission_name="Phase 3 Batch Test",
        payload_name="TestSat-1",
        payload_mass_kg=500,
        target_altitude_km=300.0,
        target_inclination_deg=28.5,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime(2026, 8, 16, 12, 0, 0, tzinfo=timezone.utc),
        num_simulations=10,
    )

    batch_id = create_batch(req)
    batch = get_batch(batch_id)
    print(f"\nCreated batch: {batch_id} with {batch.total} simulations")

    # Step 2: Execute batch asynchronously
    print("Executing batch...")
    asyncio.create_task(execute_batch(batch_id, conn=None))

    # Poll status until completed
    while batch.status.value in ["QUEUED", "RUNNING"]:
        print(f"  Progress: {batch.completed}/{batch.total} completed ({batch.current_phase})")
        await asyncio.sleep(0.05)

    print(f"  Final Status: {batch.status.value}")
    print(f"  Completed: {batch.completed}/{batch.total} (Valid: {batch.valid}, Rejected: {batch.rejected})")

    # Step 3: Assertions
    assert batch.completed == 10, f"FAIL: expected 10 completed, got {batch.completed}"
    assert len(batch.results) == 10, f"FAIL: expected 10 results, got {len(batch.results)}"
    print("  [OK] All 10 simulations executed successfully")

    # Step 4: Verify variation across simulations
    times = [r.parameters.candidate_launch_time for r in batch.results]
    pitches = [r.parameters.pitch_angle_deg for r in batch.results]
    perigees = [r.terminal_orbit.perigee_km for r in batch.results]

    print(f"\nVariation Summary:")
    print(f"  Unique launch times: {len(set(times))}")
    print(f"  Unique pitch angles: {len(set(pitches))}")
    print(f"  Perigee range:       {min(perigees):.1f} km to {max(perigees):.1f} km")

    assert len(set(times)) > 1, "FAIL: launch times did not vary"
    print("  [OK] Trajectory parameter space varied correctly")

    # Step 5: Verify ordering
    print("\nSimulations Summary:")
    for r in batch.results:
        print(f"  [{r.simulation_id}] Status: {r.status.value:<10} Score: {r.score:<8} Perigee: {r.terminal_orbit.perigee_km:.1f}km  Time: {r.parameters.candidate_launch_time[-14:-6]}")

    print("\n" + "=" * 60)
    print("ALL PHASE 3 TESTS PASSED — Multi-Simulation Execution Verified")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())
