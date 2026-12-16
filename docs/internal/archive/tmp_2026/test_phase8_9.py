"""
Phase 8 & 9 Verification Script - PDF Report Generation Test
"""
import sys
import os

# Ensure root directory is on PYTHONPATH
sys.path.insert(0, os.path.abspath("."))

from backend.plan.models import MissionRequest
from backend.plan.batch_runner import create_batch, execute_batch
from backend.routers.mission import generate_mission_batch_pdf, generate_individual_plan_pdf

async def test_phase8_9_pdf_reports():
    print("--- Starting Phase 8 & 9 PDF Report Generation Verification ---")
    
    req = MissionRequest(
        mission_name="Report Generation Test Flight",
        payload_name="Sentinel-3A",
        payload_mass_kg=1250.0,
        vehicle_class="falcon9_leo",
        launch_site_name="Cape Canaveral SLC-40",
        launch_site_lat=28.562,
        launch_site_lon=-80.577,
        target_altitude_km=300.0,
        target_inclination_deg=28.5,
        base_launch_time="2026-08-20T12:00:00Z"
    )
    
    batch = create_batch("Report Generation Test Flight", req)
    await execute_batch(batch.batch_id, num_simulations=5)
    print(f"Created Batch ID: {batch.batch_id} with {batch.total} simulations")
    
    # 1. Verify Executive Mission Batch PDF Generation
    resp_batch = await generate_mission_batch_pdf(batch.batch_id)
    pdf_bytes = resp_batch.body
    print(f"Executive Batch PDF Size: {len(pdf_bytes)} bytes")
    assert pdf_bytes.startswith(b"%PDF"), "Executive Batch PDF binary header check failed!"
    assert len(pdf_bytes) > 2000, "Executive Batch PDF size smaller than expected!"
    
    # 2. Verify Individual Candidate Plan PDF Generation
    cand_id = batch.results[0].simulation_id
    resp_cand = await generate_individual_plan_pdf(batch.batch_id, cand_id)
    cand_pdf_bytes = resp_cand.body
    print(f"Individual Candidate PDF Size: {len(cand_pdf_bytes)} bytes")
    assert cand_pdf_bytes.startswith(b"%PDF"), "Individual Candidate PDF binary header check failed!"
    assert len(cand_pdf_bytes) > 2000, "Individual Candidate PDF size smaller than expected!"
    
    print("\n--- Phase 8 & 9 Verification Complete! ALL CHECKS PASSED ---")

if __name__ == "__main__":
    import asyncio
    asyncio.run(test_phase8_9_pdf_reports())
