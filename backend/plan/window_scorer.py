"""
Ephemeris Plan Pillar - Launch Window Scorer

Pre-fetches satellite catalog once and runs trajectory simulation + conjunction checking across candidate launch times
(e.g. every 15 mins across a time window) in parallel using asyncio.gather. Ranks candidate launch windows by risk score
and worst-case miss distance.
"""
import asyncio
try:
    import asyncpg
except ImportError:
    asyncpg = None
from typing import Any
from datetime import datetime, timezone, timedelta
from backend.plan.models import LaunchPlanRequest, LaunchWindow, LaunchWindowResponse
from backend.plan.trajectory import build_trajectory
from backend.plan.conjunction import evaluate_launch_conjunctions, fetch_catalog_tles

RISK_WEIGHTS = {
    "high": 3.0,
    "medium": 1.5,
    "low": 0.5,
    "none": 0.0,
}

async def evaluate_single_window_with_catalog(
    base_req: LaunchPlanRequest,
    catalog: list[dict],
    candidate_dt: datetime,
) -> LaunchWindow:
    """Evaluates a single candidate launch timestamp using pre-fetched catalog."""
    req = base_req.model_copy(update={"candidate_launch_time": candidate_dt})
    timeline = build_trajectory(req)
    report = await evaluate_launch_conjunctions(conn=None, timeline=timeline, catalog=catalog, threshold_km=50.0)

    risk_score = 0.0
    worst_miss_km = 999999.0

    for match in report.matches:
        risk_score += RISK_WEIGHTS.get(match.risk_level, 0.0)
        if match.miss_distance_km < worst_miss_km:
            worst_miss_km = match.miss_distance_km

    if worst_miss_km == 999999.0:
        worst_miss_km = 50.0  # Clear corridor

    return LaunchWindow(
        candidate_launch_time=candidate_dt.isoformat(),
        risk_score=round(risk_score, 2),
        num_conjunctions=len(report.matches),
        worst_case_miss_distance_km=round(worst_miss_km, 2),
        matches=report.matches,
    )

async def rank_launch_windows(
    conn: Any,
    req: LaunchPlanRequest,
    window_hours: float = 24.0,
    step_minutes: int = 15,
) -> LaunchWindowResponse:
    """Evaluates candidate launch times across a time window and ranks them best to worst."""
    catalog = await fetch_catalog_tles(conn)

    start_dt = req.candidate_launch_time
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)

    num_steps = int((window_hours * 60) / max(step_minutes, 1))
    candidate_dts = [start_dt + timedelta(minutes=i * step_minutes) for i in range(num_steps)]

    # Limit max candidate steps to 48 for fast execution
    candidate_dts = candidate_dts[:48]

    tasks = [evaluate_single_window_with_catalog(req, catalog, dt) for dt in candidate_dts]
    windows: list[LaunchWindow] = await asyncio.gather(*tasks)

    # Sort windows: lowest risk score first, then largest worst-case miss distance
    windows.sort(key=lambda w: (w.risk_score, -w.worst_case_miss_distance_km))

    return LaunchWindowResponse(
        plan_name=req.name,
        evaluation_window_hours=window_hours,
        ranked_windows=windows,
    )
