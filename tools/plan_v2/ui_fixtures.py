"""
Dev-only screenshot fixtures for the Plan V2 strip (B7). Read-only, shared scope, nothing stored in the DB.

    venv\\Scripts\\python.exe -m tools.plan_v2.ui_fixtures

Runs the sweep engine (radius-v3, 14 d) for SYNTHETIC ascents (tests/fixtures/synthetic_ascent.py, not real
vehicles) over 2026-11-27 00:00-02:00 UTC and writes each summary to frontend/dev-fixtures/
(git-ignored). Prints the verdict mix of each candidate.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path("frontend/dev-fixtures")
CANDIDATES = {"close": 550.0, "alt1200": 1200.0, "alt2500": 2500.0}


def main() -> int:
    from backend.plan.sweep import SweepEngine
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document
    from backend.plan.workers import default_workers
    from tests.fixtures.synthetic_ascent import synthetic_ascent
    from tools.plan_v2.bench_sweep import load_catalogue
    from tools.plan_v2.run_sweep_live import load_context

    w0 = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
    loaded = asyncio.run(load_catalogue())
    context = asyncio.run(load_context(w0))
    print("read_only", loaded["read_only"], context["read_only"], "scope_mode", loaded["scope_mode"], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for key, alt in CANDIDATES.items():
        doc = synthetic_ascent(duration_s=900.0, step_s=15.0, target_alt_km=alt, window_start=w0, window_hours=6.0)
        traj = validate_v2_document(doc, V2Result()).trajectory
        eng = SweepEngine(traj, w0, w0 + timedelta(hours=2), loaded["catalog"], loaded["ingestion"],
                          feeds=context["feeds"], no_elements=context["no_elements"], name=f"SYNTHETIC {alt:g} km ascent")
        eng.run(default_workers())
        s = eng.summary()
        (OUT / f"sweep_{key}.json").write_text(json.dumps(s, default=str), encoding="utf-8")
        print(key, alt, s["liftoff_seconds"], "unresolved", s["unresolved_total"],
              "tiers", s["closest_approach_per_second"]["tiers"], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
