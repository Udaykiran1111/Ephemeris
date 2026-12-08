# Ephemeris API entry point with lifespan management v2
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from backend.db import init_pool, close_pool, get_pool
from backend.routers import entities, alerts, auth, cases, correlate, reports, assistant, launches, lookangle, public, subscriptions, plan, mission, ingestion, catalog


# Runtime status files live under logs/ (gitignored), never the repo root.
LOG_DIR = Path(os.getenv("EPHEMERIS_LOG_DIR", "logs"))

# Ingestion polling (CelesTrak TLE groups + daily SATCAT) is HARD-DISABLED until
# the staged OMM pipeline lands (remediation Step 3). The previous loop polled
# ten overlapping groups every 5 minutes and was being throttled by CelesTrak
# (403/404/empty bodies), leaving the catalogue stale. This is deliberately not
# controlled by ENABLE_BACKGROUND_JOBS so an existing .env cannot re-enable it.
INGESTION_POLLING_ENABLED = False


def background_jobs_enabled() -> bool:
    """Only reported at startup: the API never starts the monitors (backend.monitors runs them out of process)."""
    return os.getenv("ENABLE_BACKGROUND_JOBS", "false").strip().lower() in ("true", "1", "yes")


def _status_path(name: str) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR / name


async def run_anomaly_background_loop():
    """
    NOT STARTED by the API since 2026-12-06 (kept for reference); see backend/monitors.py.

    Runs all anomaly detection rules on a 12-hour schedule.
    First run delayed 300s (5 min) to stagger background job startup.
    All fabricated bootstrap data must be deleted before running —
    this loop produces ONLY real, rate-normalized alerts.
    """
    from datetime import datetime
    import time
    await asyncio.sleep(300)  # Initial startup delay (staggered)
    print(f"[{datetime.now().isoformat()}] [ANOMALY] Starting initial anomaly detection cycle after 300s delay...")
    while True:
        try:
            # Per-object catalog_gap alerts are no longer written: staleness is
            # one ingestion status (pipeline.status / GET /ingestion/status).
            from backend.anomaly import check_orbit_decay_and_maneuvers
            pool = get_pool()
            t0 = time.perf_counter()
            async with pool.acquire() as conn:
                decay_maneuver_count = await check_orbit_decay_and_maneuvers(conn)
            elapsed = time.perf_counter() - t0
            print(
                f"[ANOMALY] Cycle complete in {elapsed:.1f}s — "
                f"decay/maneuver alerts written: {decay_maneuver_count}"
            )
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[ANOMALY] Background loop error: {e}")
        # Run every 12 hours
        await asyncio.sleep(12 * 3600)




async def run_conjunction_background_loop():
    """
    NOT STARTED by the API since 2026-12-06 (kept for reference); see backend/monitors.py.

    Runs conjunction/co-orbital proximity detection every 6 hours.
    Checks a bounded watchlist (50 most recently tracked payloads + all stations)
    to keep pairwise checks tractable.
    First run delayed 600s (10 min) to let anomaly engine populate maneuver alerts first.
    """
    from datetime import datetime
    import time
    await asyncio.sleep(600)  # Initial startup delay (staggered)
    print(f"[{datetime.now().isoformat()}] [CONJUNCTION] Starting initial conjunction check cycle after 600s delay...")
    while True:
        try:
            from backend.conjunction import check_conjunctions, watchlist_query
            pool = get_pool()
            t0 = time.perf_counter()
            async with pool.acquire() as conn:
                # Watchlist: station modules by NORAD id + 50 most recently seen payloads
                wl_sql, wl_args = watchlist_query()
                watchlist_rows = await conn.fetch(wl_sql, *wl_args)
                entity_ids = [r["id"] for r in watchlist_rows]
                if len(entity_ids) < 2:
                    print(f"[CONJUNCTION] Watchlist too small ({len(entity_ids)} entities), skipping")
                else:
                    pairs = len(entity_ids) * (len(entity_ids) - 1) // 2
                    print(f"[CONJUNCTION] Checking {len(entity_ids)} objects ({pairs} pairs)...")
                    alerts_written = await check_conjunctions(conn, entity_ids)
                    elapsed = time.perf_counter() - t0
                    print(f"[CONJUNCTION] Cycle complete in {elapsed:.1f}s — {alerts_written} alerts written")
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[CONJUNCTION] Background loop error: {e}")
        # Run every 6 hours
        await asyncio.sleep(6 * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Production (ENV=production, the public VM): refuse demo seeding, weak secrets, a non-public deployment.
    from backend import production
    refused = production.env_refusals()
    if refused:
        raise RuntimeError("production start refused: " + "; ".join(refused))
    # Refuse to start with an unset/placeholder JWT secret (unless the explicit dev flag is set).
    from backend.config import dev_jwt_allowed, resolve_jwt_secret
    resolve_jwt_secret()  # raises JwtSecretError -> startup fails
    if dev_jwt_allowed():
        print("[main] WARNING: EPHEMERIS_ALLOW_DEV_JWT_SECRET is set; dev JWT secret may be in use.")
    await init_pool()

    # Step 16: private-data boundary. Refuse to start when it cannot be guaranteed (Space-Track rows without
    # the migration 010 views) or, on a public deployment, when any Space-Track data or setting is present.
    from backend import data_scope
    async with get_pool().acquire() as conn:
        scope_state = await data_scope.initialise(conn)        # raises PrivateDataError
        refusals = await data_scope.deployment_check(conn)
        refusals += await production.db_refusals(conn)          # demo accounts, account columns (production only)
    if refusals:
        raise data_scope.PrivateDataError("public deployment refused: " + "; ".join(refusals))
    print(f"[main] data scope: {scope_state['mode']} (Space-Track rows: {scope_state['space_track_rows']})")

    # Demo pruning/seeding: laptop only, and only with SEED_DEMO_DATA=true. Never in production.
    if not production.is_production():
        pool = get_pool()
        async with pool.acquire() as conn:
            from backend.seed_ops import prune_and_seed_db
            try:
                await prune_and_seed_db(conn)
            except Exception as e:
                print(f"[main] DB pruning and seeding failed: {e}")
            
    # Pre-load the RAG embedding model at startup, in a background thread,
    # so it never blocks a live request the first time RAG is touched.
    async def preload_rag_model():
        import asyncio
        from backend.rag import get_client, get_collection
        def _load():
            client = get_client()
            get_collection(client)  # forces the SentenceTransformer model to download/load now
            print("[RAG] Embedding model pre-loaded at startup.")
        await asyncio.get_event_loop().run_in_executor(None, _load)

    app.state.rag_preload_task = asyncio.create_task(preload_rag_model())

    # Warm the live positions cache (read-only; independent of ENABLE_BACKGROUND_JOBS, writes no alerts).
    from backend.routers.entities import warm_positions_cache
    app.state.positions_warm_task = asyncio.create_task(warm_positions_cache())

    # The API never fetches feeds. Ingestion is the staged pipeline (pipeline/), run by the scheduler
    # process; the legacy in-process loops (ingestion/ client with a browser User-Agent) were removed.
    print("[main] The API does not poll ingestion feeds (pipeline/scheduler.py does, out of process).")

    # The API never starts the alert monitors (2026-12-06). They run as a separate one-shot process,
    # `python -m backend.monitors --once`, with its own kill switches, lock and ledger (migration 013).
    if background_jobs_enabled():
        print("[main] ENABLE_BACKGROUND_JOBS is set but ignored: the API never starts alert monitors; "
              "run `python -m backend.monitors --once` (see backend/monitors.py).")
    
    yield
    
    # Clean up background tasks
    for task_attr in ('ingestion_task', 'anomaly_task', 'conjunction_task', 'satcat_task', 'rag_preload_task',
                      'positions_warm_task'):
        task = getattr(app.state, task_attr, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            
    await close_pool()


from backend import production as _production  # noqa: E402
from backend import ratelimit as _ratelimit      # noqa: E402

# Production: no /docs, /redoc or /openapi.json.
app = FastAPI(title="Ephemeris API", lifespan=lifespan, **_production.docs_kwargs())

# Step 12: compress JSON (the positions payload shrinks several-fold); small bodies are left alone.
app.add_middleware(GZipMiddleware, minimum_size=1024)
# CORS: the laptop allows any origin (VITE_API_URL dev override); production only https://$DOMAIN (the site is
# same-origin behind Caddy, so browsers on other origins get no CORS grant).
app.add_middleware(
    CORSMiddleware,
    allow_origins=_production.allowed_origins(),
    allow_methods=["*"] if not _production.is_production() else ["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"] if not _production.is_production() else ["Authorization", "Content-Type"],
)


@app.middleware("http")
async def _rate_limit(request, call_next):
    """Per-IP and per-user request limits (production, or RATE_LIMITS_ENABLED=true). See backend/ratelimit.py."""
    ip = request.client.host if request.client else "unknown"
    from backend import identity as _identity
    wait = _ratelimit.check_request(request.url.path, ip, request.headers.get("authorization"),
                                    browser=_identity.current_owner())
    if wait:
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": f"Too many requests; try again in {wait} s."}, status_code=429,
                            headers={"Retry-After": str(wait)})
    return await call_next(request)

# AUTH_MODE=open: assign/read the anonymous browser id (backend/identity.py) before the rate limiter runs.
from backend.identity import VisitorMiddleware  # noqa: E402
app.add_middleware(VisitorMiddleware)

# Outermost: refuse oversized request bodies before anything reads them (backend/bodylimit.py, audit S-01).
from backend.bodylimit import BodyLimitMiddleware  # noqa: E402
app.add_middleware(BodyLimitMiddleware)

app.include_router(entities.router)
app.include_router(alerts.router)
app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(correlate.router)
app.include_router(reports.router)
app.include_router(assistant.router)
app.include_router(launches.router)
app.include_router(lookangle.router)
app.include_router(public.router)
app.include_router(subscriptions.router)
app.include_router(plan.router)
app.include_router(mission.router)
app.include_router(ingestion.router)
app.include_router(catalog.router)


@app.get("/health")
async def health():
    """Liveness + database ping (backend/health.py). 503 when the database does not answer within 2 s."""
    from fastapi.responses import JSONResponse

    from backend import health as _health
    from backend.db import get_pool
    if await _health.db_ok(get_pool()):
        return {"status": "ok", "db": "ok"}
    return JSONResponse({"status": "error", "db": "unreachable"}, status_code=503)


@app.get("/health/status")
async def health_status():
    """One plain-text status line (ingestion, scheduler, monitors) for uptime keyword checks and the owner."""
    from fastapi.responses import PlainTextResponse

    from backend import health as _health
    from backend.db import get_pool
    level, line = await _health.status_line(get_pool())
    return PlainTextResponse(f"{line}\n", status_code=200 if level != "FAIL" else 503)
