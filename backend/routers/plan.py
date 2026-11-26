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
import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import StreamingResponse

from backend.auth import require_role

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


@router.post("/machines", response_model=CreateMachineResponse)
async def create_machine(config: MissionRequest) -> CreateMachineResponse:
    """Creates a new Machine (saved mission/vehicle configuration) - the '+ New Machine' action."""
    record = store.create_machine(config)
    return CreateMachineResponse(machine_id=record.machine_id, config=record.config, created_at=record.created_at)


@router.get("/machines", response_model=list[MachineSummary])
async def list_machines() -> list[MachineSummary]:
    """Populates the Launch // Plan history rail."""
    return store.list_machines()


@router.get("/machines/{machine_id}", response_model=MachineDetail)
async def get_machine(machine_id: str) -> MachineDetail:
    try:
        return store.get_machine_detail(machine_id)
    except MachineNotFoundError as exc:
        raise _not_found(exc)


@router.post("/machines/{machine_id}/run", response_model=StartBatchJobResponse)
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


@router.get("/machines/{machine_id}/run-status/{job_id}", response_model=BatchJobStatus)
async def get_run_status(machine_id: str, job_id: str) -> BatchJobStatus:
    """Poll target for a batch job's real progress and (once COMPLETED) its result."""
    try:
        job = tracker.get_job(job_id)
    except JobNotFoundError as exc:
        raise _not_found(exc)
    if job.machine_id != machine_id:
        raise HTTPException(status_code=404, detail="job_id does not belong to this machine_id")
    return _job_to_status(job)


@router.post("/machines/{machine_id}/best-hour", response_model=BestHourResult)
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


@router.get("/machines/{machine_id}/runs/{run_id}", response_model=MasterBatchPlanResponse)
async def get_batch_run(machine_id: str, run_id: str) -> MasterBatchPlanResponse:
    try:
        record = store.get_batch_run(machine_id, run_id)
    except (MachineNotFoundError, RunNotFoundError) as exc:
        raise _not_found(exc)
    return record.result


@router.get("/machines/{machine_id}/best-hour-runs/{run_id}", response_model=BestHourResult)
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

    buffer = generate_machine_pdf(
        config=machine.config,
        machine_id=machine.machine_id,
        batch_result=run_record.result,
        best_hour_result=run_record.best_hour_result,
    )
    filename = f"{machine.machine_id}_{run_record.run_id}_machine.pdf"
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

    try:
        buffer = generate_plan_pdf(
            config=machine.config,
            machine_id=machine.machine_id,
            batch_result=run_record.result,
            plan_ids=body.plan_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    kind = "comparison" if len(body.plan_ids) > 1 else "profile"
    filename = f"{machine.machine_id}_{run_record.run_id}_plan_{kind}.pdf"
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


@router.post("/provided-trajectory/screen")
async def screen_provided(body: ProvidedScreenRequest, response: Response,
                          authorization: str | None = Header(None)) -> dict:
    """Screen one Provided Trajectory V1 (TEME JSON) at its reference epoch.

    Read-only: freshness check first, then a sampled screen at the supplied states.
    Invalid trajectories are rejected with 422 by the ProvidedTrajectory contract.
    """
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    async with pool.acquire() as conn:
        ingestion = await get_ingestion_status(conn)
        catalog = await fetch_screening_catalog(conn, scope)   # also needed for the freshness figures
        feeds = await fetch_feed_context(conn)
        no_elements = await fetch_no_element_count(conn, body.trajectory.reference_epoch_utc, scope)
    result = await screen_provided_trajectory(body.trajectory, catalog, ingestion, name=body.name, feeds=feeds,
                                              no_elements=no_elements)
    result.update(screen_scope_fields(catalog))
    response.headers.update(response_headers(result["data_scope"]))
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
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    try:
        from backend.auth import decode_token
        return decode_token(authorization.split(" ", 1)[1]).get("sub")
    except Exception:
        return None


@router.post("/oem/validate")
async def validate_oem(request: Request) -> dict:
    """Validate a CCSDS OEM (KVN) file sent as the raw request body. Stores nothing."""
    raw = await _read_capped(request)
    out = screen_store.validate_raw(raw, "oem")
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


V2_SCREEN_DISABLED = (
    "The single-liftoff V2 screen is temporarily disabled: it would block the API for several minutes. "
    "It will run through the sweep engine in worker processes after Plan V2 step B5.")


class V2ScreenRequest(BaseModel):
    name: str = _Field(default="provided-trajectory-v2", max_length=120)
    liftoff_utc: datetime
    trajectory: dict


@router.post("/v2/screen")
async def screen_trajectory_v2(body: V2ScreenRequest, response: Response,
                               authorization: str | None = Header(None)) -> dict:
    """Screen one Provided Trajectory V2 at one liftoff time inside its declared window (Plan V2, B3).

    Converts the Earth-fixed states to TEME at that liftoff (1-s Hermite grid, no EOP: the bound is
    stated) and runs the unchanged V1 screen. Read-only; nothing is stored. 422 with reasons when the
    file is invalid or cannot be screened at that time.

    DISABLED (owner decision 2026-11-26): the V1 path runs on the API event loop and a 1-s V2 screen
    blocks the whole API for minutes (docs/plan_v2_b4_report.md section 0). Returns 503 until B5 routes
    the single-liftoff screen through the sweep engine in worker processes.
    """
    raise HTTPException(503, V2_SCREEN_DISABLED)
    from backend.plan.screen_v2 import V2ScreenRefused, check_liftoff, screen_v2_at_liftoff
    from backend.plan.trajectory_v2 import V2Result, validate_v2_document

    checked = validate_v2_document(body.trajectory, V2Result())
    if not checked.ok:
        raise HTTPException(422, {"errors": checked.as_dict()["errors"], "notes": checked.notes})
    try:
        check_liftoff(checked.trajectory, body.liftoff_utc)        # window, UTC, leap seconds: before any DB read
    except V2ScreenRefused as exc:
        raise HTTPException(422, {"errors": [str(exc)]})
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    async with pool.acquire() as conn:
        ingestion = await get_ingestion_status(conn)
        catalog = await fetch_screening_catalog(conn, scope)
        feeds = await fetch_feed_context(conn)
        no_elements = await fetch_no_element_count(conn, body.liftoff_utc, scope)
    try:
        result = await screen_v2_at_liftoff(checked.trajectory, body.liftoff_utc, catalog, ingestion,
                                            name=body.name, feeds=feeds, no_elements=no_elements)
    except V2ScreenRefused as exc:
        raise HTTPException(422, {"errors": [str(exc)]})
    result.update(screen_scope_fields(catalog))
    response.headers.update(response_headers(result["data_scope"]))
    return result


@router.post("/trajectories")
async def upload_trajectory(request: Request, format: str = Query(..., pattern="^(oem|json)$"),
                            authorization: str | None = Header(None)) -> dict:
    """Store a provided trajectory (OEM or V1 JSON, raw body) immutably, keyed by SHA-256.

    Invalid input → 422 with the same reasons list as /plan/oem/validate. Re-uploading identical
    bytes returns the existing record (created=false).
    """
    raw = await _read_capped(request)
    checked = screen_store.validate_raw(raw, format)
    if not checked["ok"]:
        raise HTTPException(422, {"errors": checked["errors"], "notes": checked["notes"], "sha256": checked["sha256"]})
    pool = get_pool()
    async with pool.acquire() as conn:
        stored = await screen_store.store_trajectory(conn, raw, format, checked, _actor(authorization))
    return {**stored, "format": format, "summary": checked["summary"], "notes": checked["notes"],
            "metadata": checked["metadata"]}


class ScreenRequest(BaseModel):
    trajectory_sha256: str = _Field(..., pattern="^[0-9a-f]{64}$")


@router.post("/screens")
async def create_screen(body: ScreenRequest, response: Response, authorization: str | None = Header(None)) -> dict:
    """Screen a stored trajectory at its reference epoch and persist the result (read-only for the catalogue)."""
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    async with pool.acquire() as conn:
        stored = await screen_store.load_trajectory(conn, body.trajectory_sha256)
        if stored is None:
            raise HTTPException(404, "No stored trajectory with that SHA-256; upload it first.")
        ingestion = await get_ingestion_status(conn)
        catalog = await fetch_screening_catalog(conn, scope)
        feeds = await fetch_feed_context(conn)
        snapshot = await screen_store.catalogue_snapshot(conn, ingestion)
        trajectory = ProvidedTrajectory.model_validate(stored["normalized"])
        no_elements = await fetch_no_element_count(conn, trajectory.reference_epoch_utc, scope)
    name = (stored["source_metadata"] or {}).get("OBJECT_NAME") or "provided-trajectory"
    result = await screen_provided_trajectory(trajectory, catalog, ingestion, name=name, feeds=feeds,
                                              no_elements=no_elements)
    result.update(screen_scope_fields(catalog))
    response.headers.update(response_headers(result["data_scope"]))
    async with pool.acquire() as conn:
        saved = await screen_store.save_screen(conn, body.trajectory_sha256, result, snapshot, _actor(authorization))
    return {**saved, "trajectory_sha256": body.trajectory_sha256, "catalogue_snapshot": snapshot,
            "screening_model": screen_store.SCREENING_MODEL, "result": result}


@router.get("/screens")
async def list_saved_screens(response: Response, limit: int = Query(20, ge=1, le=100),
                             authorization: str | None = Header(None)) -> list[dict]:
    scope = scope_from_authorization(authorization)
    response.headers.update(response_headers(scope))
    pool = get_pool()
    async with pool.acquire() as conn:
        return await screen_store.list_screens(conn, limit, scope)


@router.get("/screens/{screen_id}")
async def get_saved_screen(screen_id: int, response: Response, authorization: str | None = Header(None)) -> dict:
    scope = scope_from_authorization(authorization)
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await screen_store.get_screen(conn, screen_id, scope)     # owner-only screens: 404 for others
    if row is not None:
        response.headers.update(response_headers((row.get("result") or {}).get("data_scope") or "shared"))
    if row is None:
        raise HTTPException(404, "Screen not found.")
    return row
