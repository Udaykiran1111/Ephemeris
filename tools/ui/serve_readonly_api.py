"""Read-only API for UI screenshots (UI Batch 1). No writes, no outbound requests, no demo seeding.

    venv\\Scripts\\python.exe -m tools.ui.serve_readonly_api [--port 8000]

* SEED_DEMO_DATA=false and ENABLE_BACKGROUND_JOBS=false are forced before any backend import, and
  `backend.main` is never imported: no seeding, no RAG model load, no ingestion or monitor loops.
* Every database connection runs with default_transaction_read_only = on: PostgreSQL refuses any write.
* Mounted routers: entities, alerts, auth, launches, plan, ingestion, catalog: what the landing page,
  the Global tab and the Plan tab read. NOT mounted: public (APOD / news call upstream), assistant (LLM),
  reports, subscriptions, correlate, mission, lookangle.
* The audit writer (backend/audit.py), which read endpoints call on every request, is replaced by a no-op
  in this process only (see build_app). Backend code is unchanged.
* --scratch-db NAME (QA only): connect to a scratch database instead (name must match SCRATCH_DB, never the
  live `ephemeris`); that pool is NOT read-only, so Plan screens/sweeps and test monitor records can be written
  there. The live database is never written either way.
* GET /entities/{id}/orbit_details makes no outbound request since Part A (SATCAT from satcat_staging only).
  Its incident lookup (local RAG store) is replaced by "no incident" in this process, so no embedding model
  is loaded or downloaded.
"""
from __future__ import annotations

import os

os.environ["SEED_DEMO_DATA"] = "false"
os.environ["ENABLE_BACKGROUND_JOBS"] = "false"

import argparse  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

BLOCKED_PATHS: tuple = ()          # nothing refused since Part A (orbit_details is local-only)
SCRATCH_DB = re.compile(r"^ephemeris_(scratch_[a-z0-9_]+|seed_verify)$")


def scratch_url(live_url: str, name: str) -> str:
    """The live URL with its database name swapped for a scratch one; refuses anything else."""
    if not SCRATCH_DB.match(name or ""):
        raise SystemExit(f"refused: {name!r} is not a scratch database name")
    base, _, _db = live_url.rpartition("/")
    return f"{base}/{name}"


def build_app(scratch_db: str | None = None):
    import asyncpg
    from fastapi import FastAPI, Request
    from fastapi.middleware.gzip import GZipMiddleware
    from fastapi.responses import JSONResponse

    from backend import data_scope, db
    from backend.config import load_settings, resolve_jwt_secret
    from backend.routers import alerts, auth, catalog, entities, ingestion, launches, plan

    @asynccontextmanager
    async def lifespan(app):
        resolve_jwt_secret()
        url = load_settings().database_url
        if scratch_db:
            url = scratch_url(url.split("?")[0], scratch_db)
        db._pool = await asyncpg.create_pool(url, min_size=1, max_size=6, server_settings=(
            {} if scratch_db else {"default_transaction_read_only": "on"}))
        async with db.get_pool().acquire() as conn:
            if scratch_db:
                assert await conn.fetchval("SELECT current_database()") == scratch_db
            else:
                assert await conn.fetchval("SHOW transaction_read_only") == "on"
            await data_scope.initialise(conn)
            refusals = await data_scope.deployment_check(conn)
        if refusals:
            raise data_scope.PrivateDataError("deployment refused: " + "; ".join(refusals))
        print(f"[readonly-api] pool {'SCRATCH ' + scratch_db + ' (writable)' if scratch_db else 'read-only'}; routers: entities alerts auth launches plan ingestion catalog", flush=True)
        yield
        await db.close_pool()

    app = FastAPI(title="Ephemeris read-only API (UI screenshots)", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    # The build calls VITE_API_URL (frontend/.env: http://localhost:8000) cross-origin, as the real app allows.
    from fastapi.middleware.cors import CORSMiddleware
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def refuse_outbound_paths(request: Request, call_next):
        if any(p.match(request.url.path) for p in BLOCKED_PATHS):
            return JSONResponse({"detail": "disabled in the read-only screenshot server"}, status_code=403)
        return await call_next(request)

    # Read endpoints (positions, entity list, alerts list) INSERT an audit_log row on every request
    # (backend/audit.py, pre-existing). A read-only pool refuses that insert, and the awaited ones then fail
    # the whole request (no dots on the globe). For screenshots only, the audit writer is a no-op in THIS
    # process: nothing is written either way, and the pool stays read-only for everything else.
    from backend import audit

    async def _no_audit(*args, **kwargs):
        return None

    audit.log_action = _no_audit
    # orbit_details' incident lookup would load the RAG embedding model (possibly a download): not here.
    entities.incident_for_entity = lambda *a, **k: None
    entities.get_client = lambda *a, **k: None
    for r in (entities, alerts, auth, launches, plan, ingestion, catalog):
        if hasattr(r, "log_action"):
            r.log_action = _no_audit
        app.include_router(r.router)
    return app


def main(argv=None) -> int:
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--scratch-db", default=None, help="scratch database name (writable); never the live one")
    args = ap.parse_args(argv)
    if args.scratch_db:
        if not SCRATCH_DB.match(args.scratch_db):                   # refuse a bad name before anything starts
            raise SystemExit(f"refused: {args.scratch_db!r} is not a scratch database name")
    uvicorn.run(build_app(args.scratch_db), host="127.0.0.1", port=args.port, log_level="warning")
    assert "backend.main" not in sys.modules and "backend.seed_ops" not in sys.modules
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
