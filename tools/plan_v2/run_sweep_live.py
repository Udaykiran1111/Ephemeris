"""
Plan V2, step B5: run the synthetic 550 km sweep on the live catalogue.

    venv\\Scripts\\python.exe -m tools.plan_v2.run_sweep_live --out logs/planv2_b5_live_sweep.json

* Database: one REPEATABLE READ / READ ONLY transaction (rolled back), shared scope, through the
  same query as the Plan screen (tools.plan_v2.bench_sweep.load_catalogue). Nothing is written or
  stored anywhere except the local JSON file given with --out (git-ignored logs/).
* No network.
* Trajectory: the labelled SYNTHETIC ascent (tests/fixtures/synthetic_ascent.py, not a real vehicle),
  550 km, 900 s, supplied every 15 s, declared valid 2026-11-27 00:00-06:00 UTC.
* Engine: backend.plan.sweep with the approved workers rule (backend.plan.workers.default_workers).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timedelta, timezone


async def load_context(at: datetime) -> dict:
    """Feeds and the no-element-set count, in their own READ ONLY / REPEATABLE READ transaction (shared scope)."""
    import asyncpg

    from backend import data_scope
    from backend.config import load_settings
    from backend.plan.provided_screen import fetch_feed_context, fetch_no_element_count
    conn = await asyncpg.connect(load_settings().database_url, timeout=20)
    try:
        tx = conn.transaction(isolation="repeatable_read", readonly=True)
        await tx.start()
        try:
            ro = await conn.fetchval("SHOW transaction_read_only")
            await data_scope.initialise(conn)
            feeds = await fetch_feed_context(conn)
            no_elements = await fetch_no_element_count(conn, at, data_scope.SHARED)
        finally:
            await tx.rollback()
    finally:
        await conn.close()
    return {"read_only": ro, "feeds": feeds, "no_elements": no_elements}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--hours", type=float, default=2.0)
    args = ap.parse_args(argv)

    from backend.plan.sweep import SweepEngine
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document
    from backend.plan.workers import default_workers
    from tests.fixtures.synthetic_ascent import synthetic_ascent
    from tools.plan_v2.bench_sweep import load_catalogue, memory_mb

    w0 = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
    w1 = w0 + timedelta(hours=args.hours)
    traj = validate_v2_document(synthetic_ascent(duration_s=900.0, step_s=15.0, window_start=w0, window_hours=6.0),
                                V2Result()).trajectory
    loaded = asyncio.run(load_catalogue())
    context = asyncio.run(load_context(w0))
    workers = default_workers()
    t0 = time.perf_counter()
    eng = SweepEngine(traj, w0, w1, loaded["catalog"], loaded["ingestion"], feeds=context["feeds"],
                      no_elements=context["no_elements"], name="SYNTHETIC 550 km ascent")
    t_prep = time.perf_counter() - t0
    eng.run(workers)
    t_run = time.perf_counter() - t0 - t_prep
    s = eng.summary()
    t_sum = time.perf_counter() - t0 - t_prep - t_run
    first_blocked = s["blocked_intervals"][0]["start_utc"] if s["blocked_intervals"] else None
    detail_s, detail = None, None
    if first_blocked:
        a = time.perf_counter()
        k = eng.k_of(datetime.fromisoformat(first_blocked.replace("Z", "+00:00")))
        detail = eng.detail(k)
        detail_s = time.perf_counter() - a
    out = {
        "database": {"read_only": loaded["read_only"], "isolation": loaded["isolation"], "scope": "shared",
                     "scope_mode": loaded["scope_mode"], "catalogue_rows": len(loaded["catalog"]),
                     "ingestion_state": loaded["ingestion"].get("state"),
                     "last_success_at": str(loaded["ingestion"].get("last_success_at")),
                     "context_read_only": context["read_only"], "fetched_groups": context["feeds"]["groups"]},
        "window_utc": s["window_utc"], "workers": workers,
        "timing_s": {"prepare": round(t_prep, 1), "sweep": round(t_run, 1), "summary": round(t_sum, 1),
                     "detail_first_blocked_liftoff": None if detail_s is None else round(detail_s, 1)},
        "main_process_memory": {k: round(v, 1) for k, v in memory_mb().items()},
        "summary": s,
        "detail_at_first_blocked_liftoff": None if detail is None else {
            "liftoff_utc": detail["liftoff_utc"], "outcome": detail["outcome"], "statement": detail["statement"],
            "encounters_total": detail["encounters_total"], "encounters": detail["encounters"][:10],
            "low_confidence_total": detail["low_confidence_total"], "unresolved_total": detail["unresolved_total"]},
    }
    text = json.dumps(out, indent=2, default=str)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    digest = {k: out[k] for k in ("database", "window_utc", "workers", "timing_s", "main_process_memory")}
    digest.update({k: s[k] for k in ("window_outcome", "liftoff_seconds", "fraction_close_approach",
                                     "blocked_intervals_total", "low_confidence_intervals_total", "unresolved_total",
                                     "objects_screened", "engine")})
    digest["top_close_approach_objects"] = [
        {k: o[k] for k in ("norad_id", "name", "object_type", "liftoff_seconds", "min_miss_km", "element_age_days")}
        for o in s["top_close_approach_objects"][:15]]
    print(json.dumps(digest, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
