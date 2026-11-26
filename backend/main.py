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
    """Anomaly/conjunction loops write alerts; they run only when explicitly enabled."""
    return os.getenv("ENABLE_BACKGROUND_JOBS", "false").strip().lower() in ("true", "1", "yes")


def _status_path(name: str) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR / name


async def run_ingestion_background_loop():
    import httpx
    from datetime import datetime
    from ingestion.celestrak_client import CelesTrakClient
    from ingestion.main import run_ingestion_cycle

    with open(_status_path("background_status.txt"), "w") as f:
        f.write("Background loop starting...\n")

    client = CelesTrakClient()
    await asyncio.sleep(30)  # Initial startup delay (staggered)
    print(f"[{datetime.now().isoformat()}] [INGESTION] Starting initial TLE ingestion cycle after 30s delay...")
    while True:
        try:
            with open(_status_path("background_status.txt"), "a") as f:
                f.write("Running cycle...\n")
            pool = get_pool()
            async with httpx.AsyncClient(timeout=30) as http_client:
                new_tles = await run_ingestion_cycle(client, http_client, pool)
            with open(_status_path("background_status.txt"), "a") as f:
                f.write(f"Cycle complete: {new_tles} new TLEs ingested.\n")
        except asyncio.CancelledError:
            break
        except Exception as e:
            with open(_status_path("background_status.txt"), "a") as f:
                f.write(f"Background ingestion loop error: {e}\n")
        # Poll every 5 minutes
        await asyncio.sleep(300)


async def run_anomaly_background_loop():
    """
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




async def run_satcat_background_loop():
    """
    Runs the 24-hour daily SATCAT bulk refresh loop independently of TLE ingestion.
    Initial run delayed 900 seconds (15 min) after startup to stagger job execution.
    Includes automated Sanity Gate: aborts refresh if fetched count < 25,000 floor.
    Delegates pipeline execution to ingestion.satcat_bulk.refresh_satcat_database.
    """
    from datetime import datetime
    import time
    from ingestion.satcat_bulk import refresh_satcat_database
    
    await asyncio.sleep(900)  # Initial startup delay (staggered)
    print(f"[{datetime.now().isoformat()}] [SATCAT_DAILY] Starting initial daily SATCAT refresh cycle after 900s delay...")
    
    while True:
        try:
            log_msg = f"[{datetime.now().isoformat()}] Starting 24-hour daily SATCAT refresh cycle...\n"
            with open(_status_path("satcat_daily_status.txt"), "a") as f:
                f.write(log_msg)
            print("[SATCAT_DAILY] Starting 24-hour daily SATCAT refresh cycle...")
            
            t0 = time.time()
            pool = get_pool()
            result = await refresh_satcat_database(pool, sanity_floor=25000)
            
            dt = time.time() - t0
            success_text = (
                f"[{datetime.now().isoformat()}] SANITY GATE PASSED ({result['total_fetched']:,} records). "
                f"Daily SATCAT refresh complete in {dt:.2f}s. Update: {result['update_status']}, Insert: {result['insert_status']}\n"
            )
            with open(_status_path("satcat_daily_status.txt"), "a") as f:
                f.write(success_text)
            print(f"[SATCAT_DAILY] {success_text.strip()}")

        except asyncio.CancelledError:
            break
        except Exception as e:
            err_log = f"[{datetime.now().isoformat()}] SATCAT daily background loop error: {e}\n"
            with open(_status_path("satcat_daily_status.txt"), "a") as f:
                f.write(err_log)
            print(f"[SATCAT_DAILY] Error: {e}")

        # Sleep for 24 hours (86,400 seconds)
        await asyncio.sleep(24 * 3600)



async def run_conjunction_background_loop():
    """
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
    if refusals:
        raise data_scope.PrivateDataError("public deployment refused: " + "; ".join(refusals))
    print(f"[main] data scope: {scope_state['mode']} (Space-Track rows: {scope_state['space_track_rows']})")

    # Run DB pruning and seeding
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

    if INGESTION_POLLING_ENABLED:
        # Unreachable until Step 3 replaces this with the staged OMM pipeline worker.
        app.state.ingestion_task = asyncio.create_task(run_ingestion_background_loop())
        app.state.satcat_task = asyncio.create_task(run_satcat_background_loop())
    else:
        print("[main] Ingestion polling (TLE + SATCAT) is disabled pending the staged OMM pipeline.")

    if background_jobs_enabled():
        print("[main] ENABLE_BACKGROUND_JOBS is true; starting anomaly + conjunction loops (they write alerts).")
        # Start anomaly detection daemon loop (runs every 12h, 300s initial delay)
        app.state.anomaly_task = asyncio.create_task(run_anomaly_background_loop())
        # Start conjunction/co-orbital proximity detection (runs every 6h, 600s initial delay)
        app.state.conjunction_task = asyncio.create_task(run_conjunction_background_loop())
    else:
        print("[main] ENABLE_BACKGROUND_JOBS is not true; skipping anomaly/conjunction loops.")
    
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


app = FastAPI(title="Ephemeris API", lifespan=lifespan)

# Step 12: compress JSON (the positions payload shrinks several-fold); small bodies are left alone.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    return {"status": "ok"}
