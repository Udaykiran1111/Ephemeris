import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.abspath("d:/Downloads/ephemeris1"))

from httpx import AsyncClient, ASGITransport
from backend.db import init_pool, close_pool
from backend.main import app

async def test_filtering_endpoints():
    print("=== TESTING BACKEND API FILTERING (?filter=active vs ?filter=all) ===")
    await init_pool()
    
    out_file = "d:/Downloads/ephemeris1/tmp/task6_api_filtering_results.txt"
    
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with open(out_file, "w", encoding="utf-8") as out:
                out.write("=== TASK 6: RAW API RESPONSE COUNTS FOR ?filter=active vs ?filter=all ===\n\n")

                # 1. TEST GET /entities/stats/summary
                out.write("--- 1. GET /entities/stats/summary ---\n")
                r_stats_active = await client.get("/entities/stats/summary?filter=active")
                r_stats_all = await client.get("/entities/stats/summary?filter=all")
                
                out.write(f"GET /entities/stats/summary?filter=active [Status: {r_stats_active.status_code}]:\n")
                out.write(json.dumps(r_stats_active.json(), indent=2) + "\n\n")
                
                out.write(f"GET /entities/stats/summary?filter=all [Status: {r_stats_all.status_code}]:\n")
                out.write(json.dumps(r_stats_all.json(), indent=2) + "\n\n")

                # 2. TEST GET /entities
                out.write("--- 2. GET /entities (listing) ---\n")
                r_list_active = await client.get("/entities?filter=active&limit=5000")
                r_list_all = await client.get("/entities?filter=all&limit=5000")
                
                data_active = r_list_active.json()
                data_all = r_list_all.json()
                
                out.write(f"GET /entities?filter=active&limit=5000: Count = {len(data_active):,}\n")
                if data_active:
                    out.write(f"Sample Active Entity: {json.dumps(data_active[0], indent=2, default=str)}\n")
                    
                out.write(f"GET /entities?filter=all&limit=5000: Count = {len(data_all):,}\n")
                if data_all:
                    out.write(f"Sample All Entity: {json.dumps(data_all[0], indent=2, default=str)}\n\n")

                # 3. TEST GET /entities/positions/bulk
                out.write("--- 3. GET /entities/positions/bulk ---\n")
                r_pos_active = await client.get("/entities/positions/bulk?filter=active&limit=20000")
                r_pos_all = await client.get("/entities/positions/bulk?filter=all&limit=20000")
                
                pos_active = r_pos_active.json()
                pos_all = r_pos_all.json()
                
                out.write(f"GET /entities/positions/bulk?filter=active&limit=20000: Count = {len(pos_active):,}\n")
                out.write(f"GET /entities/positions/bulk?filter=all&limit=20000: Count = {len(pos_all):,}\n\n")

                out.write("=== TASK 6 API FILTERING TEST COMPLETE ===\n")
    finally:
        await close_pool()

if __name__ == "__main__":
    asyncio.run(test_filtering_endpoints())
