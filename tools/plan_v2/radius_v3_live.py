"""
radius-v3 on the live catalogue (owner request 2026-11-26), read-only, shared scope, nothing stored.

    venv\\Scripts\\python.exe -m tools.plan_v2.radius_v3_live --out logs/planv2_v3_live.json

One catalogue snapshot (tools.plan_v2.bench_sweep.load_catalogue + run_sweep_live.load_context: READ ONLY /
REPEATABLE READ transactions, rolled back), then in memory:
  1. unresolved objects under radius-v3 at element-set age limits 3, 5, 7 and 14 days, by class and reason,
     for the whole in-orbit catalogue and for the 550 km trajectory's altitude band, at the final sample
     of the first liftoff (window start + 900 s);
  2. the SYNTHETIC 550 km sweep (2 h, 2026-11-27 00:00 UTC) under radius-v2 / 14 d ("before") and under
     radius-v3 at 3, 5, 7 and 14 d: verdict mix, unresolved totals, closest-approach tiers.
The 14-day limit in the code is unchanged; other limits are run here for the report only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

LIMITS = (3.0, 5.0, 7.0, 14.0)
CLASS_NAMES = {0: "debris_and_rocket_bodies", 1: "other_payloads", 2: "station_keeping_constellations_and_stations"}


def object_status(model, rec, at: datetime, limit: float) -> tuple[str, str]:
    from backend.elements import satrec_from_record
    from backend.plan.conjunction import get_sat_epoch_dt_from_rec
    info = model.info(rec)
    cls = CLASS_NAMES[info.cls]
    epoch = get_sat_epoch_dt_from_rec(rec)
    try:
        satrec_from_record(rec)
    except Exception:
        return cls, "does_not_build_or_unreadable"
    if epoch is None:
        return cls, "does_not_build_or_unreadable"
    if info.unbounded is not None:
        return cls, "cannot_bound_position"
    age = (at - epoch).total_seconds() / 86400.0
    if age < 0:
        return cls, "epoch_after_screen"
    if age > limit:
        return cls, f"older_than_{limit:g}_d"
    if model.final_status(info, age, limit) == "radius_over_300_km":
        return cls, "radius_over_300_km"
    return cls, "resolved"


def count_table(model, records, at, limit) -> dict:
    c = Counter(object_status(model, r, at, limit) for r in records)
    out: dict = {}
    for (cls, status), n in sorted(c.items()):
        out.setdefault(cls, {})[status] = n
    out["total_unresolved"] = sum(n for (cls, s), n in c.items() if s != "resolved")
    out["total"] = len(records)
    return out


def run_sweep(traj, w0, w1, catalog, ingestion, context, model, limit, workers) -> dict:
    from backend.plan.sweep import SweepEngine
    t0 = time.perf_counter()
    eng = SweepEngine(traj, w0, w1, catalog, ingestion, feeds=context["feeds"], no_elements=context["no_elements"],
                      name="SYNTHETIC 550 km ascent", radius_model=model, max_age_days=limit)
    eng.run(workers)
    s = eng.summary()
    cats = s["unresolved_by_category"]                              # full list, not the capped rows
    return {"radius_model": s["radius_model_name"], "max_age_days": limit, "liftoff_seconds": s["liftoff_seconds"],
            "window_outcome": s["window_outcome"], "blocked_intervals_total": s["blocked_intervals_total"],
            "low_confidence_intervals_total": s["low_confidence_intervals_total"],
            "unresolved_total": s["unresolved_total"], "unresolved_categories": dict(cats),
            "closest_tiers": s["closest_approach_per_second"]["tiers"],
            "unresolved_banner": s["unresolved_banner"], "window_statement": s["window_statement"],
            "top_close_approach_objects": [{k: o[k] for k in ("norad_id", "name", "object_type", "liftoff_seconds",
                                                            "min_miss_km", "radius_km", "element_age_days")}
                                           for o in s["top_close_approach_objects"][:10]],
            "runtime_s": round(time.perf_counter() - t0, 1)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    from backend.plan.conjunction import prefilter_catalog_by_altitude
    from backend.plan.provided_screen import exclude_decayed
    from backend.plan.radius_model import RADIUS_V2, radius_v3
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document
    from backend.plan.workers import default_workers
    from tests.fixtures.synthetic_ascent import synthetic_ascent
    from tools.plan_v2.bench_sweep import load_catalogue
    from tools.plan_v2.run_sweep_live import load_context

    w0 = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
    w1 = w0 + timedelta(hours=2)
    traj = validate_v2_document(synthetic_ascent(duration_s=900.0, step_s=15.0, window_start=w0, window_hours=6.0),
                                V2Result()).trajectory
    loaded = asyncio.run(load_catalogue())
    context = asyncio.run(load_context(w0))
    catalog, ingestion = loaded["catalog"], loaded["ingestion"]
    v3 = radius_v3()
    at = w0 + timedelta(seconds=900)
    in_orbit, _ = exclude_decayed(catalog, w0)
    band = prefilter_catalog_by_altitude(in_orbit, max_trajectory_alt_km=549.7, buffer_km=100.0)
    out = {
        "database": {"read_only": loaded["read_only"], "context_read_only": context["read_only"],
                     "isolation": loaded["isolation"], "scope": "shared", "scope_mode": loaded["scope_mode"],
                     "catalogue_rows": len(catalog), "ingestion_state": ingestion.get("state"),
                     "last_success_at": str(ingestion.get("last_success_at"))},
        "reference_time_utc": at.isoformat(),
        "unresolved_by_limit": {
            f"{lim:g}_d": {"whole_in_orbit_catalogue": count_table(v3, in_orbit, at, lim),
                           "band_550_km_trajectory": count_table(v3, band, at, lim)} for lim in LIMITS},
    }
    workers = default_workers()
    runs = [("before: radius-v2, 14 d", RADIUS_V2, 14.0)] + [(f"radius-v3, {lim:g} d", v3, lim) for lim in LIMITS]
    out["sweeps"] = {}
    for label, model, lim in runs:
        out["sweeps"][label] = run_sweep(traj, w0, w1, catalog, ingestion, context, model, lim, workers)
        print(label, json.dumps({k: out["sweeps"][label][k] for k in ("liftoff_seconds", "unresolved_total",
                                                                         "unresolved_categories", "runtime_s")}),
              flush=True)
    text = json.dumps(out, indent=2, default=str)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
