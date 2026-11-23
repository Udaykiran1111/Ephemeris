"""
Speed verification script:
Starts FastAPI app, immediately triggers /entities/positions/bulk?filter=active
within 1 second of startup while RAG model is preloading, and measures latency.
"""
import sys
import os
import asyncio
import time
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.main import app, lifespan

async def test_bulk_positions_speed():
    print("=" * 60)
    print("VERIFICATION 4: Non-Blocking Event Loop / Speed Test")
    print("=" * 60)
    
    # Run server lifespan
    async with lifespan(app):
        # We hit the endpoint using AsyncClient with ASGI transport while background RAG preload is running
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            print("Requesting /entities/positions/bulk?filter=active immediately upon startup...")
            t0 = time.perf_counter()
            resp = await client.get("/entities/positions/bulk?filter=active")
            elapsed = time.perf_counter() - t0
            
            print(f"Status Code: {resp.status_code}")
            print(f"Response Time: {elapsed:.3f} seconds")
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
            assert elapsed < 10.0, f"Response took {elapsed:.2f}s, expected < 10s"
            
    print("RESULT: SUCCESS - Bulk positions returned fast without blocking on RAG preload.\n")

if __name__ == "__main__":
    asyncio.run(test_bulk_positions_speed())
