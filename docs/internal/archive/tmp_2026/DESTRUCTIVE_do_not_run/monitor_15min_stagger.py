"""
15-Minute Live Server Stagger Monitor
Runs server lifespan with ENABLE_BACKGROUND_JOBS=true for 930 seconds (~15.5 minutes)
and records timestamped logs showing background loops starting at ~30s, ~300s, ~600s, and ~900s.
"""
import sys
import os
import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["ENABLE_BACKGROUND_JOBS"] = "true"

from backend.main import app, lifespan

async def monitor_stagger():
    t_start = time.time()
    dt_start = datetime.now(timezone.utc)
    print("=" * 80)
    print(f"[{dt_start.isoformat()}] STARTING 15-MINUTE STAGGER LOG MONITORING")
    print(f"Boot Time: {dt_start.strftime('%H:%M:%S UTC')}")
    print("Expected Schedule:")
    print("  + 30s  (~0.5 min): Ingestion Loop Initial Cycle")
    print("  + 300s (~5.0 min): Anomaly Detection Loop Initial Cycle")
    print("  + 600s (~10.0 min): Conjunction Check Loop Initial Cycle")
    print("  + 900s (~15.0 min): SATCAT Daily Bulk Refresh Initial Cycle")
    print("=" * 80)

    async with lifespan(app):
        # Run for 920 seconds (~15.3 minutes) to capture all 4 staggered startup events
        for elapsed_sec in range(1, 925):
            await asyncio.sleep(1)
            if elapsed_sec in (30, 300, 600, 900):
                now_str = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
                print(f"[{now_str}] (+{elapsed_sec}s elapsed since boot) Checkpoint reached.")

    t_end = time.time()
    print("=" * 80)
    print(f"[{datetime.now(timezone.utc).isoformat()}] MONITORING COMPLETE ({t_end - t_start:.1f}s total execution)")
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(monitor_stagger())
