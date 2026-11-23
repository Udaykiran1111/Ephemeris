"""
Ephemeris Plan Pillar - Best Launch Hour Scanner

Standalone 24-hour brute-force scan: evaluates one candidate per hour across
a full 24h window (always 24 runs - no adaptive/coarse-to-fine shortcut, per
project decision, to guarantee a narrow risk window is never skipped between
samples). Produces a per-hour verdict with a human-readable reasoning string,
and picks a winner.

Can be run standalone (its own report) or bundled with a regular batch run,
in which case the caller folds `BestHourResult` into that run's Machine PDF
instead of presenting it as a separate document.
"""
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Callable

from backend.plan.models import MissionRequest, BestHourEntry, BestHourResult
from backend.plan.batch_runner import _evaluate_single_candidate_async
from backend.plan.conjunction import fetch_catalog_tles

SCAN_HOURS = 24


def _reasoning_for(entry_status: str, screening_outcome: str, high: int, medium: int, low: int, worst_miss_km: float | None, closest) -> str:
    if screening_outcome == "CANNOT_SCREEN":
        return "Cannot screen: catalogue data was unavailable or could not be propagated for this candidate."
    if entry_status == "REJECTED" and high > 0 and closest is not None:
        obj = closest.entity_name or f"NORAD-{closest.norad_id}"
        return (
            f"Rejected: high-risk conjunction at {closest.miss_distance_km:.2f} km with {obj} "
            f"(relative velocity {closest.relative_velocity_km_s:.2f} km/s)."
        )
    if entry_status == "REJECTED":
        return "Rejected: mission requirement (orbit accuracy or suborbital insertion) not met at this hour."
    if screening_outcome == "CLEAR":
        return "Clear corridor - no catalog objects within the screening radius at this hour."
    parts = []
    if medium:
        parts.append(f"{medium} medium-risk")
    if low:
        parts.append(f"{low} low-risk")
    detail = " and ".join(parts) if parts else "no"
    return f"Acceptable: {detail} conjunction(s) found; closest sampled approach {(worst_miss_km or 0.0):.1f} km."


async def run_best_hour_scan(
    conn: Any,
    req: MissionRequest,
    catalog: list[dict] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> BestHourResult:
    """Evaluates exactly 24 hourly candidates starting at req.candidate_launch_time."""
    run_id = f"BESTHOUR-{uuid.uuid4().hex[:8].upper()}"

    if catalog is None:
        catalog = await fetch_catalog_tles(conn)

    base_dt = req.candidate_launch_time
    if base_dt.tzinfo is None:
        base_dt = base_dt.replace(tzinfo=timezone.utc)

    entries: list[BestHourEntry] = []
    for hour_offset in range(SCAN_HOURS):
        candidate_dt = base_dt + timedelta(hours=hour_offset)
        plan_id = f"HOUR-{hour_offset:02d}"
        # Catalogue retrieval is the only DB operation here.  Evaluating a
        # screen must not create Fuse cases or mutate operational records.
        summary = await _evaluate_single_candidate_async(plan_id, req, candidate_dt, catalog, conn=None, scan_phase="hourly")
        if on_progress:
            on_progress(hour_offset + 1, SCAN_HOURS, f"Scanned hour T+{hour_offset}h ({hour_offset + 1}/{SCAN_HOURS})")

        high = summary.high_risk_count
        medium = summary.medium_risk_count
        low = summary.low_risk_count

        entries.append(
            BestHourEntry(
                hour_offset=hour_offset,
                candidate_launch_time=candidate_dt.isoformat(),
                trajectory_confidence=summary.trajectory_confidence,
                status=summary.status,
                screening_outcome=summary.screening_outcome,
                rejection_reason=summary.rejection_reason,
                risk_score=summary.score_breakdown.total_score,
                worst_miss_distance_km=summary.worst_miss_distance_km,
                total_conjunctions=summary.total_conjunctions,
                high_risk_count=high,
                medium_risk_count=medium,
                achieved_perigee_km=summary.achieved_perigee_km,
                achieved_apogee_km=summary.achieved_apogee_km,
                reasoning=_reasoning_for(summary.status, summary.screening_outcome, high, medium, low, summary.worst_miss_distance_km, summary.closest_object),
            )
        )

    acceptable_entries = [e for e in entries if e.status == "ACCEPTABLE"]
    if acceptable_entries:
        best_entry = min(acceptable_entries, key=lambda e: (e.risk_score, -(e.worst_miss_distance_km or 0.0)))
        summary_text = (
            f"Best launch hour is T+{best_entry.hour_offset}h ({best_entry.candidate_launch_time}): "
            f"{best_entry.reasoning}"
        )
    else:
        best_entry = min(entries, key=lambda e: e.risk_score) if entries else None
        summary_text = (
            "No hour in the 24h window met mission requirements; showing the least-bad candidate. "
            f"{best_entry.reasoning if best_entry else ''}"
        )

    return BestHourResult(
        run_id=run_id,
        machine_id="",  # filled in by the caller once the machine_id is known
        mission_name=req.mission_name,
        base_launch_time=base_dt.isoformat(),
        scanned_hours=SCAN_HOURS,
        entries=entries,
        best_entry=best_entry,
        summary=summary_text,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
