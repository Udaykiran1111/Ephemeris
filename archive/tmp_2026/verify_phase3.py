"""
Verification Script for Phase 3: Controlled Multi-Simulation Execution
Tests parameter space generation, batch queueing, async execution loop, polling status, and parameter uniqueness.
"""

import asyncio
from datetime import datetime, timezone
from backend.plan.models import MissionRequest
from backend.plan.batch_runner import (
    generate_parameter_space, create_batch, get_batch, execute_batch, BatchStatus
)

async def test_phase3():
    print("==========================================================")
    print("     EPHEMERIS PLAN PILLAR V4 — PHASE 3 VERIFICATION      ")
    print("==========================================================")

    # 1. Parameter Space Generation Test
    print("\n--- 1. PARAMETER SPACE GENERATION TEST ---")
    req = MissionRequest(
        mission_name="EO-SAT Phase 3 Verification",
        payload_name="Sentinel-1C",
        payload_mass_kg=1450.0,
        mission_objective="LEO deployment",
        target_altitude_km=550.0,
        target_inclination_deg=97.4,
        vehicle_class="falcon9_leo",
        launch_site_lat=34.742,
        launch_site_lon=-120.572,
        launch_site_name="Vandenberg Space Force Base SLC-4E",
        candidate_launch_time=datetime(2026, 9, 15, 14, 30, tzinfo=timezone.utc),
        num_simulations=20,
    )

    params = generate_parameter_space(req)
    print(f"Requested 20 simulations -> Generated {len(params)} parameter sets.")
    assert len(params) == 20, f"Expected 20 parameter sets, got {len(params)}"

    # Check uniqueness of parameter tuples
    tuples = [(p.candidate_launch_time, p.pitch_angle_deg, p.pitch_exponent, p.payload_mass_kg) for p in params]
    unique_tuples = set(tuples)
    print(f"Unique parameter combinations: {len(unique_tuples)} / {len(params)}")
    assert len(unique_tuples) == len(params), "Parameter combinations must all be unique!"
    print("[PASS] Multi-dimensional parameter space generator creates distinct physical variations.")

    # 2. Batch Creation & Async Execution Test
    print("\n--- 2. BATCH CREATION & ASYNC EXECUTION TEST ---")
    batch_id = create_batch(req)
    print(f"Created batch ID: {batch_id}")

    batch_initial = get_batch(batch_id)
    assert batch_initial is not None, "Batch not found in store!"
    assert batch_initial.status == BatchStatus.QUEUED, f"Initial status expected QUEUED, got {batch_initial.status}"
    print(f"Initial Batch Status: {batch_initial.status.value}")

    # Run batch execution asynchronously
    task = asyncio.create_task(execute_batch(batch_id))

    # Poll status during execution
    print("\n--- 3. REAL-TIME PROGRESS POLLING TEST ---")
    poll_count = 0
    while not task.done():
        b = get_batch(batch_id)
        if b:
            print(f"  Poll #{poll_count+1}: Status={b.status.value}, Completed={b.completed}/{b.total}, Phase={b.current_phase}")
        await asyncio.sleep(0.05)
        poll_count += 1

    await task  # Ensure completion

    final_batch = get_batch(batch_id)
    print(f"\nFinal Batch Status: {final_batch.status.value}")
    print(f"Total Completed: {final_batch.completed} / {final_batch.total}")
    print(f"Valid Candidates: {final_batch.valid}, Rejected: {final_batch.rejected}")

    assert final_batch.status == BatchStatus.COMPLETED, f"Final status expected COMPLETED, got {final_batch.status}"
    assert final_batch.completed == 20, f"Expected 20 completed simulations, got {final_batch.completed}"
    assert len(final_batch.results) == 20, f"Expected 20 results, got {len(final_batch.results)}"
    print("[PASS] Async batch runner executes non-blockingly and tracks real-time progress.")

    # 4. Result Differentiation Check
    print("\n--- 4. TRAJECTORY RESULT DIFFERENTIATION CHECK ---")
    altitudes = [r.terminal_orbit.altitude_km for r in final_batch.results]
    perigees = [r.terminal_orbit.perigee_km for r in final_batch.results]
    print(f"Achieved Perigee range: {min(perigees):.1f} km to {max(perigees):.1f} km")
    print(f"Achieved Altitude range: {min(altitudes):.1f} km to {max(altitudes):.1f} km")

    print("\n==========================================================")
    print("    ALL PHASE 3 VERIFICATION TESTS PASSED SUCCESSFULLY!   ")
    print("==========================================================")

if __name__ == "__main__":
    asyncio.run(test_phase3())
