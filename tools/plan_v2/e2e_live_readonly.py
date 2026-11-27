"""
Plan V2, step B9: READ-ONLY end-to-end check of the sliding-window flow on the live database, with the
SYNTHETIC ascent, through the real /plan router.

    venv\\Scripts\\python.exe -m tools.plan_v2.e2e_live_readonly --out logs/planv2_b9_e2e_readonly.json

Read-only is enforced by PostgreSQL, not by care: every connection this tool opens (the router's pool and
the parity snapshot) runs with default_transaction_read_only = on, so any INSERT/UPDATE/DELETE is refused
by the server. The sweep job's normal save-on-finish (B6) therefore runs and is REFUSED; the check asserts
that refusal and that the row counts of the tables the API can write are unchanged.

Why not `uvicorn backend.main:app`: the full API's startup runs `seed_ops.prune_and_seed_db`. This tool
mounts only `backend.routers.plan` on a bare FastAPI app, sets SEED_DEMO_DATA=false and
ENABLE_BACKGROUND_JOBS=false before any backend import, and asserts at the end that neither `backend.main`
nor `backend.seed_ops` was ever imported. No seeding, no RAG, no ingestion loops, no network.

Steps (each checked; the run stops on the first failure):
 1. Read-only guard: pool connections report transaction_read_only = on; a no-row UPDATE is refused.
 2. Row counts and max ids of the writable tables (before).
 3. 401 without a token; saved-sweeps list (migration 011 applied, note is None).
 4. Saved sweeps already on live are READ (get, export with warning); another user gets 404.
 5. POST /plan/v2/sweeps (2-h window, synthetic 550 km, 900 s, 15 s samples) -> 202, shared scope.
 6. Poll until COMPLETED; the save is refused by the read-only server (saved=False, reason stated).
 7. Result contents: warning, planning label, SYNTHETIC banner, radius-v3, per-second array length,
    wording lint (no 'safe', 'cleared', 'no-go', 'window open', 'probability').
 8. Another user: 404 on the job and its per-liftoff detail.
 9. Per-liftoff detail at the closest blocked second and at the window start.
10. Oracle: POST /plan/v2/screen at that second gives the same verdict and encounters as the detail.
11. Comparison with an earlier saved sweep of the same trajectory and window, if one exists.
12. Row counts and max ids (after) equal the before values.
13. Parity: the engine run directly on a read-only snapshot gives the same verdicts and intervals.
"""
from __future__ import annotations

import os

os.environ["SEED_DEMO_DATA"] = "false"            # before any backend import
os.environ["ENABLE_BACKGROUND_JOBS"] = "false"

import argparse  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

USER = "b9-e2e-synthetic"
OTHER = "b9-e2e-other"
W0 = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
NAME = "SYNTHETIC 550 km ascent (B9 e2e, read-only)"
RO = {"default_transaction_read_only": "on"}
WRITABLE_TABLES = ("plan_sweep_runs", "plan_trajectories", "plan_screen_results", "alerts", "cases",
                   "ingestion_runs", "tle_history")
FORBIDDEN = re.compile(r"\b(safe|safely|cleared|go/no-go|no-go|window open|probability)\b", re.IGNORECASE)


class Fail(AssertionError):
    pass


def check(cond: bool, what: str, log: list) -> None:
    log.append({"check": what, "ok": bool(cond)})
    print(("OK   " if cond else "FAIL ") + what, flush=True)
    if not cond:
        raise Fail(what)


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


def doc():
    from tests.fixtures.synthetic_ascent import synthetic_ascent
    return synthetic_ascent(duration_s=900.0, step_s=15.0, window_start=W0, window_hours=6.0)


def same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


async def table_stats(conn) -> dict:
    out = {}
    for t in WRITABLE_TABLES:
        if await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{t}"):
            has_id = await conn.fetchval("SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE "
                                         "table_schema = 'public' AND table_name = $1 AND column_name = 'id')", t)
            sql = f"SELECT count(*) AS n, {'max(id)' if has_id else 'NULL'} AS max_id FROM {t}"
            out[t] = dict(await conn.fetchrow(sql))
    return out


async def startup() -> dict:
    import asyncpg

    from backend import data_scope, db
    from backend.config import load_settings, resolve_jwt_secret
    resolve_jwt_secret()
    db._pool = await asyncpg.create_pool(load_settings().database_url, min_size=1, max_size=10, server_settings=RO)
    async with db.get_pool().acquire() as conn:
        state = await data_scope.initialise(conn)
        refusals = await data_scope.deployment_check(conn)
    if refusals:
        raise data_scope.PrivateDataError("deployment refused: " + "; ".join(refusals))
    return {"mode": state["mode"], "space_track_rows": state["space_track_rows"]}


async def poll(c, job_id: str, tok: dict, limit_s: float = 900) -> tuple[dict, list, float]:
    t0, phases = time.perf_counter(), []
    while True:
        await asyncio.sleep(1.0)
        j = (await c.get(f"/plan/v2/sweeps/{job_id}", headers=tok)).json()
        if not phases or phases[-1] != j["phase"]:
            phases.append(j["phase"])
        if j["status"] not in ("QUEUED", "RUNNING"):
            return j, phases, time.perf_counter() - t0
        if time.perf_counter() - t0 > limit_s:
            raise Fail(f"job {job_id} did not finish within {limit_s:g} s")


async def run(hours: float, log: list) -> dict:
    import asyncpg
    import httpx
    from fastapi import FastAPI

    from backend.auth import create_token
    from backend.db import close_pool, get_pool
    from backend.plan import sweep_store
    from backend.routers import plan

    out: dict = {"startup": await startup()}
    app = FastAPI(title="Ephemeris plan router only (B9 e2e, read-only)")
    app.include_router(plan.router)
    tok = {"Authorization": f"Bearer {create_token(USER, 'analyst', 1)}"}
    other = {"Authorization": f"Bearer {create_token(OTHER, 'analyst', 1)}"}
    w1 = W0 + timedelta(hours=hours)
    trajectory = doc()
    sha = sweep_store.canonical_sha256(trajectory)
    try:
        # 1-2. read-only guard and the before snapshot
        async with get_pool().acquire() as conn:
            check(await conn.fetchval("SHOW transaction_read_only") == "on", "pool connection is read-only", log)
            try:
                await conn.execute("UPDATE plan_sweep_runs SET name = name WHERE false")
                refused = False
            except asyncpg.exceptions.ReadOnlySQLTransactionError:
                refused = True
            check(refused, "a write (no-row UPDATE) is refused by the server", log)
            before = await table_stats(conn)
        out["tables_before"] = before

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://e2e",
                                     timeout=120) as c:
            # 3. auth and saved list
            r = await c.get("/plan/v2/saved-sweeps")
            check(r.status_code == 401, "401 without a token", log)
            r = await c.get("/plan/v2/saved-sweeps", headers=tok)
            check(r.status_code == 200 and r.json()["note"] is None, "saved list: 200, 011 applied (no note)", log)
            existing = r.json()["sweeps"]
            out["saved_existing"] = [{k: s.get(k) for k in ("id", "status", "synthetic", "window_start_utc",
                                                            "window_end_utc", "created_at")} for s in existing]

            # 4. read the saved sweeps already on live (no write)
            earlier = None
            for s in existing:
                r = await c.get(f"/plan/v2/saved-sweeps/{s['id']}", headers=tok)
                check(r.status_code == 200, f"read saved sweep #{s['id']}: 200 (summary SHA-256 verified)", log)
                row = r.json()
                if row.get("trajectory_sha256") == sha and row.get("status") == "COMPLETED" \
                        and str(row.get("window_start_utc", "")).startswith(W0.strftime("%Y-%m-%dT%H:%M")) \
                        and str(row.get("window_end_utc", "")).startswith(w1.strftime("%Y-%m-%dT%H:%M")):
                    earlier = earlier or row
                r = await c.get(f"/plan/v2/saved-sweeps/{s['id']}/export", headers=tok)
                check(r.status_code == 200 and "attachment" in r.headers.get("content-disposition", "")
                      and bool(r.json().get("warning")), f"export #{s['id']}: attachment with warning", log)
                for path in (f"/plan/v2/saved-sweeps/{s['id']}", f"/plan/v2/saved-sweeps/{s['id']}/export"):
                    r = await c.get(path, headers=other)
                    check(r.status_code == 404, f"other user: {path} 404", log)

            # 5-6. the sweep
            body = {"name": NAME, "window_start_utc": W0.isoformat(), "window_end_utc": w1.isoformat(),
                    "trajectory": trajectory}
            r = await c.post("/plan/v2/sweeps", json=body, headers=tok)
            check(r.status_code == 202, f"POST sweep -> 202 (got {r.status_code} {r.text[:300]})", log)
            job_id = r.json()["job_id"]
            check(r.json()["data_scope"] == "shared", "job is shared scope", log)
            j, phases, wall = await poll(c, job_id, tok)
            out["sweep_job"] = {"status": j["status"], "phases": phases, "wall_s": round(wall, 1),
                                "progress": j["progress"], "saved": j["saved"], "error": j["error"]}
            check(j["status"] == "COMPLETED", f"sweep COMPLETED (got {j['status']}, error={j['error']})", log)
            saved = j["saved"] or {}
            check(saved.get("saved") is False and "ReadOnlySQLTransaction" in str(saved.get("reason")),
                  f"save-on-finish refused by the read-only server ({saved})", log)
            result = j["result"]

            # 7. contents
            check(bool(result.get("warning")) and "18" in result["warning"], "result carries the 18 SDS warning", log)
            check(bool(result.get("label")), "result carries the planning pre-check label", log)
            check(result.get("synthetic") is True and bool(result.get("synthetic_banner")),
                  "result is labelled SYNTHETIC", log)
            check(result.get("radius_model_name") == "radius-v3", "radius-v3", log)
            n = int(hours * 3600) + 1
            check(result.get("liftoff_times") == n and sum(result["liftoff_seconds"].values()) == n
                  and len(result["closest_approach_per_second"]["km"]) == n,
                  f"{n:,} liftoff seconds, per-second arrays complete", log)
            check(result.get("frame_conversion", {}).get("eop") == "none", "frame conversion states no EOP", log)
            offending = [t for t in strings(result) if FORBIDDEN.search(t)]
            check(not offending, f"wording lint on the sweep result ({offending[:3]})", log)

            # 8. isolation
            r = await c.get(f"/plan/v2/sweeps/{job_id}", headers=other)
            check(r.status_code == 404, "other user: job 404", log)
            r = await c.get(f"/plan/v2/sweeps/{job_id}/at", params={"liftoff_utc": W0.isoformat()}, headers=other)
            check(r.status_code == 404, "other user: per-liftoff detail 404", log)

            # 9. per-liftoff detail
            km = result["closest_approach_per_second"]["km"]
            hits = [(d, k) for k, d in enumerate(km) if d is not None]
            k_probe = min(hits)[1] if hits else 0
            L = W0 + timedelta(seconds=k_probe)
            r = await c.get(f"/plan/v2/sweeps/{job_id}/at", params={"liftoff_utc": L.isoformat()}, headers=tok)
            check(r.status_code == 200, f"per-liftoff detail at {L:%H:%M:%S} (closest second) 200", log)
            at = r.json()
            r0 = await c.get(f"/plan/v2/sweeps/{job_id}/at", params={"liftoff_utc": W0.isoformat()}, headers=tok)
            check(r0.status_code == 200, "per-liftoff detail at the window start 200", log)
            for name, d in (("closest", at), ("start", r0.json())):
                check(bool(d.get("warning")), f"detail ({name}) carries the warning", log)
                off = [t for t in strings(d) if FORBIDDEN.search(t)]
                check(not off, f"wording lint on detail ({name}) ({off[:3]})", log)
            enc = at.get("encounters") or []
            out["probe"] = {"liftoff_utc": L.isoformat(), "k": k_probe, "engine_closest_km": km[k_probe],
                            "outcome": at.get("outcome"), "encounters": len(enc),
                            "first_encounter": enc[0] if enc else None}

            # 10. oracle: single-liftoff screen at the same second
            r = await c.post("/plan/v2/screen", json={"name": NAME, "liftoff_utc": L.isoformat(),
                                                       "trajectory": trajectory}, headers=tok)
            check(r.status_code == 202, f"POST single screen -> 202 (got {r.status_code} {r.text[:300]})", log)
            s, s_phases, s_wall = await poll(c, r.json()["job_id"], tok)
            check(s["status"] == "COMPLETED", f"single screen COMPLETED (error={s['error']})", log)
            check((s["saved"] or {}).get("saved") is False, "single screen save refused (read-only)", log)
            single = s["result"]
            out["single_job"] = {"wall_s": round(s_wall, 1), "phases": s_phases, "outcome": single.get("outcome"),
                                 "saved": s["saved"]}
            check(single.get("outcome") == at.get("outcome"), "oracle: single screen outcome == sweep detail", log)
            key = lambda e: (e.get("norad_id"), e.get("miss_distance_km"), e.get("tca"))  # noqa: E731
            check(sorted(map(key, single.get("encounters") or [])) == sorted(map(key, enc)),
                  "oracle: single screen encounters == sweep detail", log)

            # 11. earlier saved sweep of the same trajectory and window
            if earlier is not None:
                prev = earlier["summary"]
                diffs = [k for k in ("window_outcome", "liftoff_seconds", "blocked_intervals_total",
                                     "low_confidence_intervals_total", "unresolved_total", "objects_screened")
                         if not same(prev.get(k), result.get(k))]
                out["vs_saved"] = {"id": earlier["id"], "created_at": earlier.get("created_at"),
                                   "diffs": diffs, "prev": {k: prev.get(k) for k in ("window_outcome",
                                   "liftoff_seconds", "blocked_intervals_total", "unresolved_total",
                                   "objects_screened")},
                                   "element_snapshot_utc": earlier.get("element_snapshot_utc"),
                                   "catalogue_snapshot": earlier.get("catalogue_snapshot")}
                print(f"INFO vs saved sweep #{earlier['id']}: differences in {diffs or 'nothing compared'}", flush=True)

        # 12. after snapshot
        async with get_pool().acquire() as conn:
            after = await table_stats(conn)
        out["tables_after"] = after
        changed = [t for t in before if before[t] != after.get(t)]
        out["tables_changed"] = changed
        check(not [t for t in changed if t != "ingestion_runs"],
              f"no writable table changed (changed: {changed or 'none'})", log)
        if "ingestion_runs" in changed:   # only the scheduler writes it; this process cannot (read-only)
            print("INFO ingestion_runs changed during the run: the scheduler, not this read-only process", flush=True)

        out["result_digest"] = {k: result.get(k) for k in (
            "window_utc", "window_outcome", "window_statement", "liftoff_seconds", "fraction_close_approach",
            "blocked_intervals_total", "low_confidence_intervals_total", "unresolved_total", "objects_screened",
            "radius_model", "frame_conversion", "sampling", "not_screened_note", "unresolved_banner", "engine")}
        out["closest_tiers"] = result["closest_approach_per_second"].get("tiers")
        out["top_close_approach_objects"] = result.get("top_close_approach_objects")
        out["_result"] = result
        return out
    finally:
        await close_pool()


def parity(hours: float, result: dict, log: list) -> dict:
    """Engine run directly on a READ ONLY snapshot (as B5's run_sweep_live): same verdicts and intervals."""
    from backend.plan.sweep import SweepEngine
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document
    from backend.plan.workers import default_workers
    from tools.plan_v2.bench_sweep import load_catalogue
    from tools.plan_v2.run_sweep_live import load_context

    traj = validate_v2_document(doc(), V2Result()).trajectory
    loaded = asyncio.run(load_catalogue())
    ctx = asyncio.run(load_context(W0))
    eng = SweepEngine(traj, W0, W0 + timedelta(hours=hours), loaded["catalog"], loaded["ingestion"],
                      feeds=ctx["feeds"], no_elements=ctx["no_elements"], name=NAME)
    eng.run(default_workers())
    s = eng.summary()
    keys = ("window_outcome", "liftoff_seconds", "blocked_intervals", "low_confidence_intervals", "unresolved_total",
            "objects_screened")
    diffs = [k for k in keys if not same(s.get(k), result.get(k))]
    check(loaded["read_only"] == "on" and ctx["read_only"] == "on", "parity snapshot read-only", log)
    check(not diffs, f"parity: API job == direct engine on {', '.join(keys)} (diffs: {diffs})", log)
    return {"compared": list(keys), "diffs": diffs}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--hours", type=float, default=2.0)
    args = ap.parse_args(argv)
    log: list = []
    out: dict = {"checks": log, "env": {k: os.environ.get(k) for k in ("SEED_DEMO_DATA", "ENABLE_BACKGROUND_JOBS")},
                 "started_utc": datetime.now(timezone.utc).isoformat()}
    code = 0
    try:
        out.update(asyncio.run(run(args.hours, log)))
        result = out.pop("_result")
        out["parity"] = parity(args.hours, result, log)
        check("backend.main" not in sys.modules and "backend.seed_ops" not in sys.modules,
              "backend.main / seed_ops never imported (no demo seeding possible)", log)
    except Fail as exc:
        out["failed"], code = str(exc), 1
    out["finished_utc"] = datetime.now(timezone.utc).isoformat()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, default=str)
    print(json.dumps({k: v for k, v in out.items() if k not in ("checks", "top_close_approach_objects")},
                     indent=2, default=str)[:6000])
    print(f"{sum(c['ok'] for c in log)}/{len(log)} checks passed")
    return code


if __name__ == "__main__":
    sys.exit(main())
