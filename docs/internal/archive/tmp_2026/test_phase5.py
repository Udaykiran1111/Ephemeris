import asyncio
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fastapi.testclient import TestClient
from backend.main import app

def test_phase5_endpoints():
    with TestClient(app) as client:
        print("--- 1. Testing GET /mission/launch-sites ---")
        r = client.get("/mission/launch-sites")
        assert r.status_code == 200
        sites = r.json()
        print(f"Status: {r.status_code}, Sites Count: {len(sites)}")
        assert len(sites) >= 100, f"Expected >= 100 sites, got {len(sites)}"
        first_site = sites[0]
        print(f"Sample site: {first_site['name']} ({first_site['id']}) at ({first_site['latitude']}, {first_site['longitude']})")

        print("\n--- 2. Testing GET /mission/weather ---")
        r_w = client.get(f"/mission/weather?site_id={first_site['id']}")
        assert r_w.status_code == 200
        w_data = r_w.json()
        print(f"Status: {r_w.status_code}, Weather: {w_data}")
        assert w_data["is_display_only"] is True, "Weather must be flagged as display_only"

        print("\n--- 3. Testing GET /mission/vehicles ---")
        r_v = client.get("/mission/vehicles")
        assert r_v.status_code == 200
        vehicles = r_v.json()
        print(f"Status: {r_v.status_code}, Vehicles Count: {len(vehicles)}")
        assert len(vehicles) == 8, f"Expected 8 vehicles, got {len(vehicles)}"
        print(f"Sample vehicle: {vehicles[0]['name']} (Isp: {vehicles[0]['isp_s']}s)")

        print("\n--- 4. Testing POST /mission/simulations & Polling ---")
        payload = {
            "mission_name": "Phase 5 Verification Mission",
            "payload_name": "Sentinel-5 test",
            "payload_mass_kg": 1500,
            "target_altitude_km": 500,
            "target_inclination_deg": 97.4,
            "vehicle_class": "falcon9_leo",
            "launch_site_lat": first_site["latitude"],
            "launch_site_lon": first_site["longitude"],
            "launch_site_name": first_site["name"],
            "candidate_launch_time": "2026-08-20T10:00:00Z",
            "num_simulations": 10
        }
        r_b = client.post("/mission/simulations", json=payload)
        assert r_b.status_code == 200
        b_data = r_b.json()
        batch_id = b_data["batch_id"]
        print(f"Created batch {batch_id}, initial status: {b_data['status']}")

        # Wait for completion
        import time
        for _ in range(30):
            r_s = client.get(f"/mission/simulations/{batch_id}")
            s_data = r_s.json()
            if s_data["status"] in ("COMPLETED", "FAILED"):
                print(f"Final batch status: {s_data}")
                break
            time.sleep(0.2)

        print("\n--- 5. Testing GET /mission/simulations/{batch_id}/results ---")
        r_res = client.get(f"/mission/simulations/{batch_id}/results")
        assert r_res.status_code == 200
        results_data = r_res.json()
        print(f"Results Status: {r_res.status_code}, Total: {results_data['total']}, Valid: {results_data['valid']}, Rejected: {results_data['rejected']}")

        print("\n--- Phase 5 Verification Complete! ALL CHECKS PASSED ---")

if __name__ == "__main__":
    test_phase5_endpoints()
