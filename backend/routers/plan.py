"""
Ephemeris Plan Pillar - FastAPI Router (backend/routers/plan.py)

Wires the Launch // Plan UI to:
  - Machine CRUD + history (backend.plan.history_store, in-memory for now)
  - The V4 Pareto batch engine (backend.plan.batch_runner), run as a
    background job with real progress polling (backend.plan.job_tracker)
    rather than a single blocking call
  - The 24h best-launch-hour scanner (backend.plan.best_hour), standalone or bundled
  - PDF export (backend.plan.pdf_report)

This REPLACES the old V1 backend/routers/plan.py entirely (the old
/plan/trajectory, /plan/conjunction-check, /plan/launch-window, /plan/save,
/plan/launch-plans endpoints - all superseded by the Machine-based flow
below). main.py's `app.include_router(plan.router)` line needs NO changes -
this file still exports a `router` object at the same import path.

DB WIRING, FIXED VERSION - READ THIS:
The first version of this file passed a FastAPI request-scoped connection
(via `Depends(get_db_conn)`, a generator dependency using `yield`) into a
background task started with `asyncio.create_task(...)`. That is broken:
a `yield`-style FastAPI dependency is torn down (its connection released
back to the pool) the instant the HTTP request's response is sent - but the
background task keeps running long after that, meaning two things race to
use the exact same asyncpg connection at once. That produced this exact
runtime error:
    asyncpg.exceptions._base.InterfaceError: cannot perform operation:
    another operation is in progress
and a poisoned connection could then get handed to the NEXT request too,
which is why other endpoints started failing right after.

The fix: nothing that outlives the HTTP request may depend on a
request-scoped connection. `run_batch`'s background task now receives the
POOL itself (not a connection), and acquires its own connection in its own
`async with pool.acquire()` block, scoped to exactly how long the job
actually runs. `run_best_hour` (which does NOT background anything - it
awaits the scan directly in the request handler) now also acquires its own
connection directly rather than through the `Depends` dependency, for the
same reason and for consistency - there is now exactly one pattern for
touching the database in this file, and it's the one that can't race.
"""
import contextlib
import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import StreamingResponse

from backend.auth import require_role

from backend.audit import log_action
from backend.db import get_pool
from backend.plan.models import (
    MissionRequest,
    CreateMachineResponse,
    MachineSummary,
    MachineDetail,
    RunBatchRequest,
    StartBatchJobResponse,
    BatchJobStatus,
    MasterBatchPlanResponse,
    BestHourResult,
    MachinePdfRequest,
    PlanPdfRequest,
)
from backend.plan.history_store import store, MachineNotFoundError, RunNotFoundError
from backend.plan.batch_runner import execute_adaptive_batch, estimate_batch_candidate_count
from backend.plan.conjunction import fetch_catalog_tles
from backend.plan.best_hour import run_best_hour_scan
from backend.plan.pdf_report import generate_machine_pdf, generate_plan_pdf
from backend.plan.job_tracker import tracker, JobNotFoundError

# Every /plan route (machines, runs, best-hour, PDFs, provided-trajectory screen, OEM validate,
# trajectory upload, saved screens) requires a valid token with at least the analyst role.
router = APIRouter(prefix="/plan", tags=["plan"], dependencies=[Depends(require_role("analyst"))])


LEGACY_TIERS_ENV = "ENABLE_LEGACY_TRAJECTORY_TIERS"
LEGACY_GONE = ("The machine batch sweep and best-hour scan are parked with the legacy vehicle simulator. They are "
               "available only with ENABLE_LEGACY_TRAJECTORY_TIERS=true on the owner's machine, never on the public "
               "deployment. Use the Provided Trajectory screens instead.")


def legacy_tiers_enabled() -> bool:
    import os
    return (os.getenv(LEGACY_TIERS_ENV) or "").strip().lower() in ("true", "1", "yes")


def require_legacy_tiers() -> None:
    if not legacy_tiers_enabled():
        raise HTTPException(status_code=410, detail=LEGACY_GONE)


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


def _job_to_status(job) -> BatchJobStatus:
    return BatchJobStatus(
        job_id=job.job_id,
        machine_id=job.machine_id,
        status=job.status,
        total=job.total,
        completed=job.completed,
        phase=job.phase,
        batch_result=job.batch_result,
        best_hour_result=job.best_hour_result,
        error=job.error,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


async def _run_batch_job(job_id: str, machine_id: str, config: MissionRequest, also_scan_best_hour: bool, pool: Any) -> None:
    """
    Background task: runs the batch (+ optional best-hour scan), streaming
    progress into job_tracker. Takes the POOL, not a connection.

    DB connection strategy: acquire a connection ONLY for the two brief
    operations that actually need it (fetching the TLE catalog once, and
    the standalone best-hour scan), then immediately release it. The long
    multi-candidate batch loop runs entirely in-memory after that (passing
    the pre-fetched catalog and conn=None, which skips the optional per-match
    anomaly-check/Fuse-escalation DB calls). This keeps pool connections
    available to all other endpoints for the full batch duration.
    """
    try:
        # 1. Fetch the TLE catalog once, then release the connection immediately.
        async with pool.acquire() as conn:
            catalog = await fetch_catalog_tles(conn)

        # 2. Run the entire batch in-memory (conn=None → no per-match DB queries).
        batch_result = await execute_adaptive_batch(
            conn=None,
            req=config,
            catalog=catalog,
            on_progress=lambda completed, total, phase: tracker.mark_progress(job_id, completed, phase, total=total),
        )

        best_hour_result: BestHourResult | None = None
        if also_scan_best_hour:
            batch_total = estimate_batch_candidate_count(config)
            # Best-hour scan: acquire a fresh short-lived connection for its own catalog fetch.
            async with pool.acquire() as conn:
                raw_best_hour = await run_best_hour_scan(
                    conn,
                    config,
                    on_progress=lambda completed, total, phase: tracker.mark_progress(job_id, batch_total + completed, phase, total=batch_total + total),
                )
            best_hour_result = raw_best_hour.model_copy(update={"machine_id": machine_id})
            store.add_best_hour_run(machine_id, best_hour_result)

        store.add_batch_run(machine_id, batch_result, best_hour_result)
        tracker.mark_completed(job_id, batch_result, best_hour_result)
    except Exception as exc:  # noqa: BLE001
        tracker.mark_failed(job_id, str(exc))


@router.post("/machines", response_model=CreateMachineResponse, dependencies=[Depends(require_legacy_tiers)])
async def create_machine(config: MissionRequest) -> CreateMachineResponse:
    """Creates a new Machine (saved mission/vehicle configuration) - the '+ New Machine' action."""
    record = store.create_machine(config)
    return CreateMachineResponse(machine_id=record.machine_id, config=record.config, created_at=record.created_at)


@router.get("/machines", response_model=list[MachineSummary], dependencies=[Depends(require_legacy_tiers)])
async def list_machines() -> list[MachineSummary]:
    """Populates the Launch // Plan history rail."""
    return store.list_machines()


@router.get("/machines/{machine_id}", response_model=MachineDetail, dependencies=[Depends(require_legacy_tiers)])
async def get_machine(machine_id: str) -> MachineDetail:
    try:
        return store.get_machine_detail(machine_id)
    except MachineNotFoundError as exc:
        raise _not_found(exc)


@router.post("/machines/{machine_id}/run", response_model=StartBatchJobResponse, dependencies=[Depends(require_legacy_tiers)])
async def run_batch(machine_id: str, body: RunBatchRequest) -> StartBatchJobResponse:
    """
    Starts the V4 candidate sweep (optionally + a bundled best-hour scan) as a
    background job and returns immediately with a job_id. Poll
    GET /plan/machines/{machine_id}/run-status/{job_id} for real progress and
    the final result - this does NOT block until the batch finishes.

    Does NOT depend on a request-scoped DB connection (see module docstring)
    - the pool itself is fetched here and handed to the background task,
    which acquires its own connection with its own lifetime.
    """
    try:
        machine = store.get_machine(machine_id)
    except MachineNotFoundError as exc:
        raise _not_found(exc)

    total = estimate_batch_candidate_count(machine.config) + (24 if body.also_scan_best_hour else 0)
    job = tracker.create_job(machine_id, total)

    pool = get_pool()
    asyncio.create_task(_run_batch_job(job.job_id, machine_id, machine.config, body.also_scan_best_hour, pool))

    return StartBatchJobResponse(job_id=job.job_id, machine_id=machine_id, total=total)


@router.get("/machines/{machine_id}/run-status/{job_id}", response_model=BatchJobStatus, dependencies=[Depends(require_legacy_tiers)])
async def get_run_status(machine_id: str, job_id: str) -> BatchJobStatus:
    """Poll target for a batch job's real progress and (once COMPLETED) its result."""
    try:
        job = tracker.get_job(job_id)
    except JobNotFoundError as exc:
        raise _not_found(exc)
    if job.machine_id != machine_id:
        raise HTTPException(status_code=404, detail="job_id does not belong to this machine_id")
    return _job_to_status(job)


@router.post("/machines/{machine_id}/best-hour", response_model=BestHourResult, dependencies=[Depends(require_legacy_tiers)])
async def run_best_hour(machine_id: str) -> BestHourResult:
    """
    Standalone 24h best-launch-hour scan, with its own report. Runs
    synchronously (bounded at 24 candidates) inside this request handler -
    acquires its own connection directly (see module docstring) rather than
    via a `Depends` dependency, so its lifetime is unambiguous.
    """
    try:
        machine = store.get_machine(machine_id)
    except MachineNotFoundError as exc:
        raise _not_found(exc)

    pool = get_pool()
    async with pool.acquire() as conn:
        raw_result = await run_best_hour_scan(conn, machine.config)

    result = raw_result.model_copy(update={"machine_id": machine_id})
    store.add_best_hour_run(machine_id, result)
    return result


@router.get("/machines/{machine_id}/runs/{run_id}", response_model=MasterBatchPlanResponse, dependencies=[Depends(require_legacy_tiers)])
async def get_batch_run(machine_id: str, run_id: str) -> MasterBatchPlanResponse:
    try:
        record = store.get_batch_run(machine_id, run_id)
    except (MachineNotFoundError, RunNotFoundError) as exc:
        raise _not_found(exc)
    return record.result


@router.get("/machines/{machine_id}/best-hour-runs/{run_id}", response_model=BestHourResult, dependencies=[Depends(require_legacy_tiers)])
async def get_best_hour_run(machine_id: str, run_id: str) -> BestHourResult:
    try:
        record = store.get_best_hour_run(machine_id, run_id)
    except (MachineNotFoundError, RunNotFoundError) as exc:
        raise _not_found(exc)
    return record.result


@router.post("/pdf/machine")
async def export_machine_pdf(body: MachinePdfRequest) -> StreamingResponse:
    try:
        machine = store.get_machine(body.machine_id)
        run_record = store.get_batch_run(body.machine_id, body.run_id)
    except (MachineNotFoundError, RunNotFoundError) as exc:
        raise _not_found(exc)
    try:
        from backend.data_scope import ensure_exportable as _ensure_exportable
        _ensure_exportable(run_record.result, run_record.best_hour_result)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    from io import BytesIO

    from backend.plan.workers import WorkerTimeout, _kw_call, machine_pdf_bytes, run_in_worker
    try:
        buffer = BytesIO(await run_in_worker(_kw_call, machine_pdf_bytes, dict(
            config=machine.config, machine_id=machine.machine_id, batch_result=run_record.result,
            best_hour_result=run_record.best_hour_result)))           # off the event loop (worker process)
    except WorkerTimeout as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    filename = f"{machine.machine_id}_{run_record.run_id}_machine.pdf"
    await log_action("anonymous", "export_pdf", "plan_machine", None,
                     {"machine_id": machine.machine_id, "run_id": run_record.run_id, "kind": "machine"})
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/pdf/plan")
async def export_plan_pdf(body: PlanPdfRequest) -> StreamingResponse:
    try:
        machine = store.get_machine(body.machine_id)
        run_record = store.get_batch_run(body.machine_id, body.run_id)
    except (MachineNotFoundError, RunNotFoundError) as exc:
        raise _not_found(exc)
    try:
        from backend.data_scope import ensure_exportable as _ensure_exportable
        _ensure_exportable(run_record.result)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    from io import BytesIO

    from backend.plan.workers import WorkerTimeout, _kw_call, plan_pdf_bytes, run_in_worker
    try:
        buffer = BytesIO(await run_in_worker(_kw_call, plan_pdf_bytes, dict(
            config=machine.config, machine_id=machine.machine_id, batch_result=run_record.result,
            plan_ids=body.plan_ids)))                                 # off the event loop (worker process)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except WorkerTimeout as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    kind = "comparison" if len(body.plan_ids) > 1 else "profile"
    filename = f"{machine.machine_id}_{run_record.run_id}_plan_{kind}.pdf"
    await log_action("anonymous", "export_pdf", "plan_machine", None,
                     {"machine_id": machine.machine_id, "run_id": run_record.run_id, "kind": kind,
                      "plan_ids": list(body.plan_ids)})
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─── Provided trajectory V1: single screen at the reference epoch (Step 8c) ────
from pydantic import BaseModel, Field as _Field, model_validator  # noqa: E402

from backend.plan.trajectory_v2 import WRONG_ENDPOINT_FOR_V2, is_v2_document, validate_v2  # noqa: E402

from backend.plan.models import ProvidedTrajectory  # noqa: E402
from backend.plan.provided_screen import (  # noqa: E402
    fetch_feed_context, fetch_no_element_count, fetch_screening_catalog, screen_provided_trajectory,
)
from pipeline.status import get_ingestion_status  # noqa: E402


class ProvidedScreenRequest(BaseModel):
    name: str = _Field(default="provided-trajectory", max_length=120)
    trajectory: ProvidedTrajectory

    @model_validator(mode="before")
    @classmethod
    def _v2_goes_elsewhere(cls, data):
        # The V1 model is unchanged; a V2 file only gets a message that names the right endpoint.
        if isinstance(data, dict) and is_v2_document(data.get("trajectory")):
            raise ValueError(WRONG_ENDPOINT_FOR_V2)
        return data


def _v1_screen_checks(trajectory) -> None:
    """422 above the point limit (before any catalogue work)."""
    from backend.plan.screen_limits import point_limit_error
    too_many = point_limit_error(len(trajectory.points))
    if too_many:
        raise HTTPException(422, too_many)


async def _v1_screen(trajectory, catalog, ingestion, *, user: str | None = None, **kwargs) -> dict:
    """The unchanged V1 screen, run in a worker process so the API is never blocked (Plan V2, B5).
    The caller holds _v1_admitted(user) (per-user slot + global admission) for the whole request."""
    from backend.plan.workers import WorkerTimeout, run_v1_screen_in_worker
    _v1_screen_checks(trajectory)
    try:
        return await run_v1_screen_in_worker(trajectory, catalog, ingestion, **kwargs)
    except WorkerTimeout as exc:
        raise HTTPException(503, str(exc))


@contextlib.contextmanager
def _v1_admitted(authorization: str | None):
    """Before any catalogue load: one running screen per user (browser), a global admission limit, and in open
    mode a per-IP hourly cap (cookies can be dropped). 409 / 429 with a plain message."""
    from backend import identity
    from backend.plan.screen_limits import ScreenBusy, v1_admission
    visitor = identity.current_visitor()
    if visitor is not None:
        from backend import ratelimit
        per_hour = ratelimit._int_env("SCREENS_PER_IP_PER_HOUR", 20)
        wait = ratelimit.requests_window.hit("screenip:" + visitor["ip"], per_hour, 3600.0)
        if wait:
            raise HTTPException(429, f"This address has run {per_hour} screens in the last hour; "
                                     f"try again in {max(1, wait // 60)} min.", headers={"Retry-After": str(wait)})
    try:
        cm = v1_admission(_actor(authorization))
        cm.__enter__()
    except ScreenBusy as exc:
        raise HTTPException(409, str(exc))
    try:
        yield
    finally:
        cm.__exit__(None, None, None)


@router.post("/provided-trajectory/screen")
async def screen_provided(body: ProvidedScreenRequest, response: Response,
                          authorization: str | None = Header(None)) -> dict:
    """Screen one Provided Trajectory V1 (TEME JSON) at its reference epoch.

    Read-only: freshness check first, then a sampled screen at the supplied states.
    Invalid trajectories are rejected with 422 by the ProvidedTrajectory contract; more than 120 points is a
    422 too, and a second running screen for the same user a 409 (backend.plan.screen_limits).
    """
    _v1_screen_checks(body.trajectory)
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    with _v1_admitted(authorization):
        async with pool.acquire() as conn:
            ingestion = await get_ingestion_status(conn)
            catalog = await fetch_screening_catalog(conn, scope)   # also needed for the freshness figures
            feeds = await fetch_feed_context(conn)
            no_elements = await fetch_no_element_count(conn, body.trajectory.reference_epoch_utc, scope)
        result = await _v1_screen(body.trajectory, catalog, ingestion, name=body.name, feeds=feeds,
                                  no_elements=no_elements, user=_actor(authorization))
    result.update(screen_scope_fields(catalog))
    response.headers.update(response_headers(result["data_scope"]))
    await log_action(_actor(authorization) or "anonymous", "screen_provided", "plan_screen", None,
                     {"name": body.name, "data_scope": result["data_scope"], "stored": False})
    return result


# ─── Step 7: OEM upload, immutable trajectory storage, persisted screens ─────────
from fastapi import Header, Query, Request  # noqa: E402

from backend.plan import screen_store  # noqa: E402
from fastapi import Response  # noqa: E402
from backend.data_scope import (  # noqa: E402
    ensure_exportable, response_headers, scope_from_authorization, screen_scope_fields,
)
from backend.plan.oem import MAX_FILE_BYTES  # noqa: E402


async def _read_capped(request: Request, limit: int = MAX_FILE_BYTES) -> bytes:
    """Raw request body, refusing anything over `limit` bytes without buffering it all."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, f"File is {int(declared):,} bytes; the limit is {limit:,} bytes.")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, f"File exceeds the {limit:,}-byte limit.")
        chunks.append(chunk)
    return b"".join(chunks)


def _actor(authorization: str | None) -> str | None:
    from backend import identity
    if identity.is_open():
        return identity.current_owner()                     # the anonymous browser; tokens are ignored
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    try:
        from backend.auth import decode_token
        return decode_token(authorization.split(" ", 1)[1]).get("sub")
    except Exception:
        return None


@router.post("/oem/validate")
async def validate_oem(request: Request, window_start: str | None = Query(None, max_length=40),
                       window_end: str | None = Query(None, max_length=40)) -> dict:
    """Validate a CCSDS OEM (KVN) file sent as the raw request body. Stores nothing.
    window_start / window_end (UTC): the slice a screen would cover (default the first 2 hours)."""
    raw = await _read_capped(request)
    out = await asyncio.to_thread(screen_store.validate_raw, raw, "oem", window_start, window_end)
    out.pop("trajectory", None)              # validation answer only; the upload endpoint stores it
    return out


@router.post("/v2/validate")
async def validate_trajectory_v2(request: Request) -> dict:
    """Validate a Provided Trajectory V2 (Earth-fixed, launch-relative JSON) sent as the raw body.

    Stores nothing, converts nothing and screens nothing (Plan V2, Step B1). Every problem is
    reported together (capped at 50).
    """
    raw = await _read_capped(request)
    out = validate_v2(raw).as_dict()
    out.pop("trajectory", None)              # validation answer only
    return out


from datetime import datetime  # noqa: E402


class V2ScreenRequest(BaseModel):
    name: str = _Field(default="provided-trajectory-v2", max_length=120)
    liftoff_utc: datetime
    trajectory: dict


class V2SweepRequest(BaseModel):
    name: str = _Field(default="provided-trajectory-v2", max_length=120)
    window_start_utc: datetime
    window_end_utc: datetime
    trajectory: dict


async def _load_screen_inputs(scope: str, at: datetime) -> tuple[dict, list[dict], dict, int, dict]:
    pool = get_pool()
    async with pool.acquire() as conn:
        ingestion = await get_ingestion_status(conn)
        catalog = await fetch_screening_catalog(conn, scope)
        feeds = await fetch_feed_context(conn)
        no_elements = await fetch_no_element_count(conn, at, scope)
        snapshot = await screen_store.catalogue_snapshot(conn, ingestion)
    return ingestion, catalog, feeds, no_elements, snapshot


async def _start_v2_job(name: str, trajectory_doc: dict, start: datetime, end: datetime, kind: str,
                        authorization: str | None) -> dict:
    """Validate, check the window (before any DB read), load the catalogue, start a sweep job (Plan V2, B5)."""
    import asyncio

    from backend.plan.screen_v2 import V2ScreenRefused, check_window
    from backend.plan.sweep import SweepEngine
    from backend.plan.sweep_jobs import SweepBusy, SweepRateLimited, tracker
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document
    from backend.plan.workers import default_workers, max_sweep_seconds

    checked = validate_v2_document(trajectory_doc, V2Result())
    if not checked.ok:
        raise HTTPException(422, {"errors": checked.as_dict()["errors"], "notes": checked.notes})
    traj = checked.trajectory
    try:
        check_window(traj, start, end)                      # UTC, declared window, limit, leap seconds
    except V2ScreenRefused as exc:
        raise HTTPException(422, {"errors": [str(exc)]})
    scope = scope_from_authorization(authorization)
    owner = _actor(authorization)
    from backend import identity
    visitor = identity.current_visitor()
    if visitor is not None:                                 # open mode: cookies can be dropped, so also per IP
        from backend import ratelimit
        per_hour = ratelimit._int_env("SWEEPS_PER_IP_PER_HOUR", 6)
        wait = ratelimit.requests_window.hit("sweepip:" + visitor["ip"], per_hour, 3600.0, record=False)
        if wait:
            raise HTTPException(429, f"This address has started {per_hour} sweeps in the last hour; "
                                     f"try again in {max(1, wait // 60)} min.", headers={"Retry-After": str(wait)})
    if tracker.busy(owner):                                 # refuse before the catalogue load (~4 s); create()
        raise HTTPException(409, "You already have a sweep running or queued. "   # re-checks under its lock
                                 "Wait for it to finish, then try again.")
    ingestion, catalog, feeds, no_elements, snapshot = await _load_screen_inputs(scope, start)
    try:
        check_window(traj, start, end, ingestion)           # adds the 7-day lead limit
    except V2ScreenRefused as exc:
        raise HTTPException(422, {"errors": [str(exc)]})
    try:
        job = tracker.create(owner, scope, kind)
        if visitor is not None:                             # count only sweeps that actually started
            ratelimit.requests_window.hit("sweepip:" + visitor["ip"], 10 ** 9, 3600.0)
    except SweepRateLimited as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)})
    except SweepBusy as exc:
        raise HTTPException(409, str(exc))
    scope_fields = screen_scope_fields(catalog)
    from backend.plan import sweep_store
    from backend.plan.conjunction import MAX_SCREENABLE_TLE_AGE_DAYS
    from backend.plan.radius_model import radius_v3
    meta = {
        "owner_user_id": owner, "name": name, "trajectory_sha256": sweep_store.canonical_sha256(trajectory_doc),
        "synthetic": traj.source.synthetic, "window_start_utc": start, "window_end_utc": end,
        "liftoff_times": int((end - start).total_seconds()) + 1, "radius_model_name": radius_v3().name,
        "radius_model": radius_v3().label, "max_element_age_days": MAX_SCREENABLE_TLE_AGE_DAYS,
        "element_snapshot_utc": ingestion.get("last_success_at"), "catalogue_snapshot": snapshot,
        "element_sources": scope_fields.get("element_sources"),
    }

    async def on_finish(finished) -> dict:
        async with get_pool().acquire() as conn:
            saved = await sweep_store.save_sweep(conn, job=finished, meta=meta)
        if saved.get("saved"):
            try:
                await log_action(owner or "anonymous", "save_sweep", "plan_sweep", saved["id"],
                                 {"job_id": finished.job_id, "kind": kind, "status": finished.status})
            except Exception as exc:                       # the sweep is saved; never undo that over an audit row
                print(f"[plan] audit row for saved sweep {saved['id']} failed: {type(exc).__name__}")
        return saved

    def build():
        return SweepEngine(traj, start, end, catalog, ingestion, feeds=feeds, no_elements=no_elements, name=name)

    def finalize(engine) -> dict:
        if kind == "single":
            out = engine.detail(0)
            out["engine_stats"] = engine.summary()["engine"]
        else:
            out = engine.summary()
        out.update(scope_fields)
        return out

    await log_action(owner or "anonymous", "start_sweep" if kind == "window" else "start_screen_v2", "plan_sweep",
                     None, {"job_id": job.job_id, "kind": kind, "name": name, "data_scope": scope,
                            "window_start_utc": start.isoformat(), "window_end_utc": end.isoformat()})
    asyncio.get_running_loop().create_task(
        tracker.run(job, build, default_workers(), max_sweep_seconds(), finalize, on_finish))
    return {"job_id": job.job_id, "status": job.status, "kind": kind,
            "status_url": f"/plan/v2/sweeps/{job.job_id}", "data_scope": scope}


@router.post("/v2/screen", status_code=202)
async def screen_trajectory_v2(body: V2ScreenRequest, authorization: str | None = Header(None)) -> dict:
    """Screen one Provided Trajectory V2 at one liftoff time (Plan V2, B5).

    Runs through the sweep engine in worker processes (a window of length zero), so the API is never
    blocked. Returns 202 with a job id; poll GET /plan/v2/sweeps/{job_id} for progress and the
    V1-shaped result. 422 when the file is invalid or the liftoff cannot be screened (before any DB read).
    """
    return await _start_v2_job(body.name, body.trajectory, body.liftoff_utc, body.liftoff_utc, "single",
                               authorization)


@router.post("/v2/sweeps", status_code=202)
async def start_sweep_v2(body: V2SweepRequest, authorization: str | None = Header(None)) -> dict:
    """Sweep every liftoff second of a window for a Provided Trajectory V2 (Plan V2, B5).

    Read-only for the catalogue. When the job finishes (any final status) its summary is saved to
    plan_sweep_runs for the requesting user (B6, migration 011; at most 20 kept per user) and an audit
    row is written; a request without a user identity is not saved. 202 with a job id; 409 when a sweep
    is running and another is queued."""
    return await _start_v2_job(body.name, body.trajectory, body.window_start_utc, body.window_end_utc, "window",
                               authorization)


def _job_or_404(job_id: str, authorization: str | None):
    from backend.plan.sweep_jobs import JobNotFound, tracker
    try:
        return tracker.get(job_id, _actor(authorization), scope_from_authorization(authorization))
    except JobNotFound:
        raise HTTPException(404, "No such sweep job.")


@router.get("/v2/sweeps/{job_id}")
async def get_sweep_v2(job_id: str, response: Response, authorization: str | None = Header(None)) -> dict:
    job = _job_or_404(job_id, authorization)
    response.headers.update(response_headers(job.scope))
    return job.public()


@router.post("/v2/sweeps/{job_id}/cancel")
async def cancel_sweep_v2(job_id: str, authorization: str | None = Header(None)) -> dict:
    from backend.plan.sweep_jobs import tracker
    job = _job_or_404(job_id, authorization)
    out = tracker.cancel(job).public()
    await log_action(_actor(authorization) or "anonymous", "cancel_sweep", "plan_sweep", None, {"job_id": job_id})
    return out


# ─── B6: saved sweeps (migration 011) ─────────────────────────────────────────────

@router.get("/v2/saved-sweeps")
async def list_saved_sweeps_v2(response: Response, authorization: str | None = Header(None)) -> dict:
    """The requester's own saved sweeps, newest first (at most 20 are kept per user)."""
    from backend.plan import sweep_store
    scope = scope_from_authorization(authorization)
    async with get_pool().acquire() as conn:
        applied = await sweep_store.table_exists(conn)
        rows = await sweep_store.list_sweeps(conn, _actor(authorization), scope)
    response.headers.update(response_headers(scope))
    return {"sweeps": rows, "retention_per_user": sweep_store.RETENTION_PER_USER,
            "note": None if applied else sweep_store.NOT_APPLIED}


async def _saved_or_404(sweep_id: int, authorization: str | None) -> dict:
    from backend.plan import sweep_store
    async with get_pool().acquire() as conn:
        row = await sweep_store.get_sweep(conn, sweep_id, _actor(authorization), scope_from_authorization(authorization))
    if row is None:
        raise HTTPException(404, "No such saved sweep.")
    return row


@router.get("/v2/saved-sweeps/{sweep_id}")
async def get_saved_sweep_v2(sweep_id: int, response: Response, authorization: str | None = Header(None)) -> dict:
    """One saved sweep with its summary. 404 unless the requester started it (owner-scope: owner scope only)."""
    row = await _saved_or_404(sweep_id, authorization)
    response.headers.update(response_headers(row["data_scope"]))
    return row


@router.get("/v2/saved-sweeps/{sweep_id}/export")
async def export_saved_sweep_v2(sweep_id: int, authorization: str | None = Header(None)):
    """JSON download of a saved sweep, with the conjunction-assessment warning. Refused (403) for owner-scope
    sweeps (Space-Track User Agreement), as for screens."""
    from fastapi.responses import JSONResponse

    from backend.plan.wording import CONJUNCTION_ASSESSMENT_WARNING, SYNTHETIC_BANNER
    row = await _saved_or_404(sweep_id, authorization)
    try:
        ensure_exportable(row)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    body = {"warning": CONJUNCTION_ASSESSMENT_WARNING,
            "synthetic_banner": SYNTHETIC_BANNER if row.get("synthetic") else None, "sweep": row}
    await log_action(_actor(authorization) or "anonymous", "export_json", "plan_sweep", sweep_id, {})
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="ephemeris_sweep_{sweep_id}.json"'})


@router.get("/v2/sweeps/{job_id}/at")
async def sweep_detail_v2(job_id: str, response: Response, liftoff_utc: datetime = Query(...),
                          authorization: str | None = Header(None)) -> dict:
    """The full V1-shaped result for one liftoff second of a completed sweep."""
    import asyncio
    job = _job_or_404(job_id, authorization)
    if job.status != "COMPLETED" or job.engine is None:
        raise HTTPException(409, f"The sweep is {job.status.lower()}; details exist only for a completed sweep.")
    if liftoff_utc.tzinfo is None:
        raise HTTPException(422, "liftoff_utc must be a UTC time ('Z' or +00:00).")
    try:
        k = job.engine.k_of(liftoff_utc)
        if not 0 <= k <= job.engine.K:
            raise ValueError("liftoff outside the swept window")
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    out = await asyncio.get_running_loop().run_in_executor(None, job.engine.detail, k)
    out.update({"data_scope": job.result.get("data_scope"), "element_sources": job.result.get("element_sources")})
    response.headers.update(response_headers(job.scope))
    return out


@router.post("/trajectories")
async def upload_trajectory(request: Request, format: str = Query(..., pattern="^(oem|json)$"),
                            window_start: str | None = Query(None, max_length=40),
                            window_end: str | None = Query(None, max_length=40),
                            authorization: str | None = Header(None)) -> dict:
    """Store a provided trajectory (OEM or V1 JSON, raw body) immutably, keyed by SHA-256.

    Invalid input → 422 with the same reasons list as /plan/oem/validate. Re-uploading identical
    bytes returns the existing record (created=false).
    """
    raw = await _read_capped(request)
    checked = await asyncio.to_thread(screen_store.validate_raw, raw, format, window_start, window_end)
    if not checked["ok"]:
        raise HTTPException(422, {"errors": checked["errors"], "notes": checked["notes"], "sha256": checked["sha256"]})
    pool = get_pool()
    async with pool.acquire() as conn:
        stored = await screen_store.store_trajectory(conn, raw, format, checked, _actor(authorization))
    await log_action(_actor(authorization) or "anonymous", "upload_trajectory", "plan_trajectory", None,
                     {"sha256": stored["sha256"], "created": stored["created"], "format": format})
    return {**stored, "format": format, "summary": checked["summary"], "notes": checked["notes"],
            "metadata": checked["metadata"]}


class ScreenRequest(BaseModel):
    trajectory_sha256: str = _Field(..., pattern="^[0-9a-f]{64}$")
    # OEM only: the slice to screen (UTC, inside the file's usable span); default the first 2 hours.
    window_start_utc: str | None = _Field(None, max_length=40)
    window_end_utc: str | None = _Field(None, max_length=40)


@router.post("/screens")
async def create_screen(body: ScreenRequest, response: Response, authorization: str | None = Header(None)) -> dict:
    """Screen a stored trajectory at its reference epoch and persist the result (read-only for the catalogue)."""
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    with _v1_admitted(authorization):
        async with pool.acquire() as conn:
            stored = await screen_store.load_trajectory(conn, body.trajectory_sha256)
            if stored is None:
                raise HTTPException(404, "No stored trajectory with that SHA-256; upload it first.")
            sliced = None
            if stored["source_format"] == "OEM":
                raw = await screen_store.load_raw(conn, body.trajectory_sha256)
                sliced = await asyncio.to_thread(screen_store.validate_raw, bytes(raw), "oem",
                                                 body.window_start_utc, body.window_end_utc)
                if not sliced["ok"]:
                    raise HTTPException(422, {"errors": sliced["errors"], "notes": sliced["notes"]})
                trajectory = ProvidedTrajectory.model_validate(sliced["trajectory"])
            elif body.window_start_utc or body.window_end_utc:
                raise HTTPException(422, "A screening window applies to OEM files only.")
            else:
                trajectory = ProvidedTrajectory.model_validate(stored["normalized"])
            ingestion = await get_ingestion_status(conn)
            catalog = await fetch_screening_catalog(conn, scope)
            feeds = await fetch_feed_context(conn)
            snapshot = await screen_store.catalogue_snapshot(conn, ingestion)
            no_elements = await fetch_no_element_count(conn, trajectory.reference_epoch_utc, scope)
        meta = stored["source_metadata"] or {}
        excluded = None
        if sliced is not None:
            from backend.plan.provided_screen import self_exclusion
            catalog, excluded = self_exclusion(catalog, meta.get("OBJECT_ID"), meta.get("COMMENT_NORAD_ID"),
                                               trajectory=trajectory)
        name = meta.get("OBJECT_NAME") or "provided-trajectory"
        result = await _v1_screen(trajectory, catalog, ingestion, name=name, feeds=feeds, no_elements=no_elements,
                                  user=_actor(authorization))
        if sliced is not None:
            result["screened_slice"] = sliced["summary"]["slice"]
            result["source_file"] = sliced["summary"]["file"]
            result["self_exclusion"] = excluded
            result["warnings"] = ([excluded["statement"]] if excluded else []) + [
                sliced["summary"]["slice"]["statement"]] + list(result.get("warnings") or [])
    result.update(screen_scope_fields(catalog))
    response.headers.update(response_headers(result["data_scope"]))
    async with pool.acquire() as conn:
        saved = await screen_store.save_screen(conn, body.trajectory_sha256, result, snapshot, _actor(authorization))
    await log_action(_actor(authorization) or "anonymous", "save_screen", "plan_screen", saved["screen_id"],
                     {"trajectory_sha256": body.trajectory_sha256, "data_scope": saved.get("data_scope")})
    return {**saved, "trajectory_sha256": body.trajectory_sha256, "catalogue_snapshot": snapshot,
            "screening_model": screen_store.SCREENING_MODEL, "result": result}


@router.get("/screens")
async def list_saved_screens(response: Response, limit: int = Query(20, ge=1, le=100),
                             authorization: str | None = Header(None)) -> list[dict]:
    scope = scope_from_authorization(authorization)
    response.headers.update(response_headers(scope))
    pool = get_pool()
    async with pool.acquire() as conn:
        return await screen_store.list_screens(conn, limit, scope, _actor(authorization))


@router.get("/screens/{screen_id}")
async def get_saved_screen(screen_id: int, response: Response, authorization: str | None = Header(None)) -> dict:
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await screen_store.get_screen(conn, screen_id, scope, _actor(authorization))   # others' screens: 404
    if row is not None:
        response.headers.update(response_headers((row.get("result") or {}).get("data_scope") or "shared"))
    if row is None:
        raise HTTPException(404, "Screen not found.")
    return row


@router.get("/screens/{screen_id}/export")
async def export_saved_screen(screen_id: int, authorization: str | None = Header(None)):
    """JSON download of a saved V1/OEM screen with the conjunction-assessment warning (and the SYNTHETIC
    banner when the trajectory was flagged). Refused (403) for owner-scope screens, as for sweeps."""
    from fastapi.encoders import jsonable_encoder
    from fastapi.responses import JSONResponse

    from backend.plan.wording import CONJUNCTION_ASSESSMENT_WARNING, SYNTHETIC_BANNER
    scope = scope_from_authorization(authorization)
    async with get_pool().acquire() as conn:
        row = await screen_store.get_screen(conn, screen_id, scope, _actor(authorization))
    if row is None:
        raise HTTPException(404, "Screen not found.")
    try:
        ensure_exportable(row.get("result") or {})
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    synthetic = (row.get("result") or {}).get("synthetic")
    body = {"warning": CONJUNCTION_ASSESSMENT_WARNING,
            "synthetic_banner": SYNTHETIC_BANNER if synthetic else None,
            "screen": jsonable_encoder(row)}
    await log_action(_actor(authorization) or "anonymous", "export_json", "plan_screen", screen_id, {})
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="ephemeris_screen_{screen_id}.json"'})


@router.get("/wording")
async def plan_wording() -> dict:
    """The fixed result wording (one source: backend/plan/wording.py), for the frontend to show before any
    result exists. No data; nothing written."""
    from backend.plan.wording import CONJUNCTION_ASSESSMENT_WARNING, SYNTHETIC_BANNER
    return {"warning": CONJUNCTION_ASSESSMENT_WARNING, "synthetic_banner": SYNTHETIC_BANNER}
