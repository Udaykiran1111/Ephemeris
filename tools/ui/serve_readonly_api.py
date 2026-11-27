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


def build_app():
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
        db._pool = await asyncpg.create_pool(load_settings().database_url, min_size=1, max_size=6,
                                             server_settings={"default_transaction_read_only": "on"})
        async with db.get_pool().acquire() as conn:
            assert await conn.fetchval("SHOW transaction_read_only") == "on"
            await data_scope.initialise(conn)
            refusals = await data_scope.deployment_check(conn)
        if refusals:
            raise data_scope.PrivateDataError("deployment refused: " + "; ".join(refusals))
        print("[readonly-api] pool read-only; routers: entities alerts auth launches plan ingestion catalog", flush=True)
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
    args = ap.parse_args(argv)
    uvicorn.run(build_app(), host="127.0.0.1", port=args.port, log_level="warning")
    assert "backend.main" not in sys.modules and "backend.seed_ops" not in sys.modules
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
