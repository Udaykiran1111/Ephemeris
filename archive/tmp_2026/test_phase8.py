"""
Phase 8 Verification Test — Auditable Mission Analysis Report PDF

Tests:
1. Create a MissionRequest & batch
2. Execute batch simulations
3. Call generate_mission_batch_pdf(batch_id) directly
4. Verify returned bytes start with %PDF header and exceed minimum file size
5. Save generated PDF to tmp/mission_report_test.pdf for inspection
"""
import sys
import asyncio
from datetime import datetime, timezone

sys.path.insert(0, ".")

from backend.plan.models import MissionRequest
from backend.plan.batch_runner import create_batch, get_batch, execute_batch
from backend.routers.mission import generate_mission_batch_pdf

print("=" * 60)
print("PHASE 8 VERIFICATION TEST — Mission Analysis PDF Report")
print("=" * 60)

async def main():
    req = MissionRequest(
        mission_name="Sentinel-1 Polar Ascent Analysis",
        payload_name="Sentinel-1 SAR Satellite",
        payload_mass_kg=2300.0,
        vehicle_class="falcon9_leo",
        launch_site_name="Vandenberg SLC-4E",
        launch_site_lat=34.632,
        launch_site_lon=-120.611,
        target_altitude_km=500.0,
        target_inclination_deg=97.4,
        candidate_launch_time=datetime.now(timezone.utc),
        num_simulations=5,
    )

    batch_id = create_batch(req)
    print(f"Created batch: {batch_id}")

    await execute_batch(batch_id, conn=None)
    batch = get_batch(batch_id)
    print(f"Executed batch: {batch.completed}/{batch.total} completed ({batch.valid} valid, {batch.rejected} rejected)")

    # Call PDF generator function directly
    resp = await generate_mission_batch_pdf(batch_id)
    pdf_bytes = resp.body

    assert pdf_bytes.startswith(b"%PDF"), f"FAIL: Returned content does not start with %PDF header"
    assert len(pdf_bytes) > 2000, f"FAIL: PDF size {len(pdf_bytes)} bytes is too small"

    print(f"\n  [OK] PDF generated successfully! Size: {len(pdf_bytes):,} bytes")
    print(f"  [OK] Media Type: {resp.media_type}")

    # Write out PDF to tmp directory for verification
    output_path = "d:\\Downloads\\ephemeris1\\tmp\\mission_report_test.pdf"
    with open(output_path, "wb") as f:
        f.write(pdf_bytes)

    print(f"  [OK] Saved PDF to {output_path}")
    print("\n" + "=" * 60)
    print("ALL PHASE 8 TESTS PASSED — Auditable Mission PDF Report Verified")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())
