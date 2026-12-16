"""
Phase 7 Verification Script - Selected Plan Persistence Test
"""
import sys
import os
from datetime import datetime, timezone

# Ensure root directory is on PYTHONPATH
sys.path.insert(0, os.path.abspath("."))

from backend.plan.models import LaunchPlanRequest
from backend.routers.plan import save_launch_plan, list_launch_plans, get_launch_plan

class MockConn:
    async def fetchval(self, query, *args):
        return "11111111-2222-3333-4444-555555555555"
    async def execute(self, query, *args):
        return "OK"
    async def fetch(self, query, *args):
        return [{
            "id": "11111111-2222-3333-4444-555555555555",
            "name": "Persisted Test Plan",
            "launch_site_lat": 28.562,
            "launch_site_lon": -80.577,
            "target_apogee_km": 300.0,
            "target_perigee_km": 200.0,
            "target_inclination_deg": 28.5,
            "vehicle_class": "falcon9_leo",
            "candidate_launch_time": "2026-08-20T12:00:00Z",
            "created_at": "2026-08-16T18:00:00Z"
        }]
    async def fetchrow(self, query, *args):
        return {
            "id": "11111111-2222-3333-4444-555555555555",
            "name": "Persisted Test Plan",
            "launch_site_lat": 28.562,
            "launch_site_lon": -80.577,
            "target_apogee_km": 300.0,
            "target_perigee_km": 200.0,
            "target_inclination_deg": 28.5,
            "vehicle_class": "falcon9_leo",
            "candidate_launch_time": "2026-08-20T12:00:00Z",
            "created_at": "2026-08-16T18:00:00Z"
        }
    def transaction(self):
        class Tx:
            async def __aenter__(self): return self
            async def __aexit__(self, *a): pass
        return Tx()

async def test_phase7_persistence():
    print("--- Starting Phase 7 Selected Plan Persistence Verification ---")
    conn = MockConn()
    
    req = LaunchPlanRequest(
        name="Persisted Test Plan",
        launch_site_lat=28.562,
        launch_site_lon=-80.577,
        target_apogee_km=300.0,
        target_perigee_km=200.0,
        target_inclination_deg=28.5,
        vehicle_class="falcon9_leo",
        candidate_launch_time=datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc),
        payload_mass_kg=1200.0
    )
    
    # 1. Test Save Launch Plan
    res = await save_launch_plan(req, conn=conn)
    print(f"Save Plan Response: {res}")
    assert res["status"] == "saved"
    assert "id" in res
    
    # 2. Test List Launch Plans
    saved_plans = await list_launch_plans(limit=10, conn=conn)
    print(f"Retrieved Saved Plans Count: {len(saved_plans)}")
    assert len(saved_plans) > 0
    assert saved_plans[0]["name"] == "Persisted Test Plan"
    
    print("\n--- Phase 7 Verification Complete! ALL CHECKS PASSED ---")

if __name__ == "__main__":
    import asyncio
    asyncio.run(test_phase7_persistence())
