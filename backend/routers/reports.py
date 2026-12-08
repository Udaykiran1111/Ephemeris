from fastapi import HTTPException, APIRouter, Depends, Query
from fastapi.responses import Response
from backend.db import get_pool
from backend.auth import get_current_user
from backend.audit import log_action
from backend.reports import build_situation_report
from backend.alert_report import build_alert_report

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/situation")
async def situation_report(
    hours: int = Query(24, ge=1, le=168),
    user: dict = Depends(get_current_user),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        pdf_bytes = await build_situation_report(conn, hours)

    await log_action(user["username"], "generate_report", "situation_report", None, {"hours": hours})

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ephemeris_situation_{hours}h.pdf"'},
    )


@router.get("/alerts")
async def alerts_report(
    hours: int = Query(336, ge=1, le=8760, description="Look-back window in hours (default 14 days)"),
    status: str | None = Query(None, pattern="^(open|acknowledged|dismissed)$"),
    user: dict = Depends(get_current_user),
):
    """Downloadable PDF listing all alerts in the time window with rule/severity breakdown charts."""
    pool = get_pool()
    async with pool.acquire() as conn:
        pdf_bytes = await build_alert_report(conn, hours, status)

    await log_action(user["username"], "generate_report", "alert_report", None, {"hours": hours, "status": status})

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ephemeris_alerts_{hours}h.pdf"'},
    )


@router.get("/case/{case_id}")
async def case_report(
    case_id: int,
    user: dict = Depends(get_current_user),
):
    """Downloadable PDF for a specific case: details, investigation notes, linked alerts, entity orbital summary."""
    from backend.case_report import build_case_report
    pool = get_pool()
    from backend.routers.cases import owns_case
    async with pool.acquire() as conn:
        if not await owns_case(conn, case_id, user):        # open mode: only the browser that created it
            raise HTTPException(404, "Case not found")
        pdf_bytes = await build_case_report(conn, case_id)

    await log_action(user["username"], "generate_report", "case_report", case_id, {})

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ephemeris_case_{case_id}.pdf"'},
    )

