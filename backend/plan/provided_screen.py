"""
Provided-trajectory screening, OEM-first Plan tab (Step 8c).

One customer-supplied TEME ephemeris (Provided Trajectory V1) is screened against
the public catalogue at exactly its reference epoch. The launch time is locked:
an absolute state sequence cannot be shifted to another liftoff time and remain a
physically valid trajectory.

Order of work, so a verdict is never shown without its data context:
  1. catalogue freshness (ingestion status; element-set ages of the objects that
     can reach the trajectory's altitude band) — a STALE catalogue stops here;
  2. sampled screening at the supplied states (no interpolation between them);
  3. verdict: CLEAR | CLOSE_APPROACH | CANNOT_SCREEN.

CLEAR is worded as "no qualifying encounter in the available catalogue at this
sampling resolution" — never "safe" or "cleared". No database writes: the
screen passes conn=None, so no case escalation or precedent lookup happens.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.plan.conjunction import (
    CONFIDENCE_SCREENING_MULTIPLIER,
    MAX_SCREENABLE_TLE_AGE_DAYS,
    evaluate_launch_conjunctions,
    get_sat_epoch_dt_from_rec,
    prefilter_catalog_by_altitude,
)
from backend.plan.models import LaunchPlanRequest, ProvidedTrajectory
from backend.plan.trajectory import build_trajectory

CLEAR_STATEMENT = "No qualifying encounter in the available catalogue at this sampling resolution"
SCREENING_LABEL = "TLE-based screening, not operational"
LAUNCH_TIME_LOCK_REASON = (
    "Launch time is locked to the trajectory's reference epoch. A provided TEME ephemeris is an absolute "
    "sequence of states; shifting it to another liftoff time would not describe a physically valid "
    "trajectory, so it is screened only at the time it was generated for."
)
CURRENT_ELEMENT_AGE_DAYS = 3.0
BASE_RADIUS_KM = 50.0          # evaluate_launch_conjunctions threshold_km
ENCOUNTER_LIST_CAP = 25
STATE_LABELS = {"OK": "Ingestion current", "DEGRADED": "Ingestion degraded", "STALE": "Ingestion stale"}
# A note written for the multi-candidate machine flow; it does not apply when the
# launch time is locked to the reference epoch.
_SWEEP_NOTE_PREFIX = "Candidate launch times shift only the screening timestamps"


async def fetch_screening_catalog(conn: Any) -> list[dict]:
    """Newest usable element set per object, with decay_date so decayed objects can be excluded."""
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (e.id) e.id AS entity_id, e.norad_id, e.name, e.object_type, e.decay_date,
               th.line1, th.line2, th.element_format, th.omm
        FROM entities e
        JOIN tle_history_usable th ON th.entity_id = e.id
        WHERE (th.line1 IS NOT NULL AND th.line2 IS NOT NULL) OR th.omm IS NOT NULL
        ORDER BY e.id, th.epoch DESC
        """
    )
    return [dict(r) for r in rows]


def sampling_summary(trajectory: ProvidedTrajectory) -> dict:
    ts = [p.t_sec for p in trajectory.points]
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    return {
        "points": len(ts),
        "duration_s": ts[-1],
        "max_gap_s": max(gaps) if gaps else 0.0,
        "interpolation": "none — screened at the supplied states only",
    }


def exclude_decayed(catalog: list[dict], at: datetime) -> tuple[list[dict], int]:
    """Objects whose SATCAT decay date is before the screening date are not in orbit then."""
    kept, dropped = [], 0
    for rec in catalog:
        decay = rec.get("decay_date")
        if decay is not None and decay < at.date():
            dropped += 1
        else:
            kept.append(rec)
    return kept, dropped


def element_age_summary(records: list[dict], at: datetime) -> dict:
    current = aging = stale = future = unreadable = 0
    max_age = None
    for rec in records:
        epoch = get_sat_epoch_dt_from_rec(rec)
        if epoch is None:
            unreadable += 1
            continue
        age = (at - epoch).total_seconds() / 86400.0
        if age < 0:
            future += 1
            continue
        max_age = age if max_age is None else max(max_age, age)
        if age <= CURRENT_ELEMENT_AGE_DAYS:
            current += 1
        elif age <= MAX_SCREENABLE_TLE_AGE_DAYS:
            aging += 1
        else:
            stale += 1
    return {
        "objects_in_altitude_band": len(records),
        "current_le_3d": current,
        "aging_3_to_14d": aging,
        "stale_over_14d": stale,
        "epoch_after_screen_time": future,
        "unreadable_epoch": unreadable,
        "max_age_days": None if max_age is None else round(max_age, 2),
    }


async def screen_provided_trajectory(
    trajectory: ProvidedTrajectory,
    catalog: list[dict],
    ingestion: dict,
    name: str = "provided-trajectory",
) -> dict:
    epoch = trajectory.reference_epoch_utc.astimezone(timezone.utc)
    timeline = build_trajectory(LaunchPlanRequest(
        name=name, launch_site_lat=0.0, launch_site_lon=0.0,
        candidate_launch_time=epoch, provided_trajectory=trajectory,
    ))
    sampling = sampling_summary(trajectory)
    in_orbit, decayed_excluded = exclude_decayed(catalog, epoch)
    max_alt = max(p.alt_km for p in timeline.points)
    band = prefilter_catalog_by_altitude(in_orbit, max_trajectory_alt_km=max_alt, buffer_km=100.0)
    freshness = {
        "ingestion_state": ingestion.get("state"),
        "ingestion_label": ingestion.get("label") or STATE_LABELS.get(ingestion.get("state"), "Ingestion status unknown"),
        "ingestion_reasons": list(ingestion.get("reasons") or []),
        "last_success_at": ingestion.get("last_success_at"),
        "catalogue_objects": len(catalog),
        "decayed_before_epoch_excluded": decayed_excluded,
        **element_age_summary(band, epoch),
    }
    result: dict = {
        "label": SCREENING_LABEL,
        "launch_time_utc": epoch.isoformat().replace("+00:00", "Z"),
        "launch_time_locked": True,
        "launch_time_lock_reason": LAUNCH_TIME_LOCK_REASON,
        "reference_frame": trajectory.reference_frame,
        "sampling": sampling,
        "freshness": freshness,
        "screening_radius_km_min": BASE_RADIUS_KM * CONFIDENCE_SCREENING_MULTIPLIER["provided"],
        "max_trajectory_altitude_km": round(max_alt, 1),
        "encounters": [],
        "encounters_total": 0,
        "warnings": [w for w in timeline.data_quality_warnings if not w.startswith(_SWEEP_NOTE_PREFIX)],
        "screened_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    # 1. Freshness gate: a stale catalogue never produces a verdict other than CANNOT_SCREEN.
    if ingestion.get("state") == "STALE":
        result.update(
            outcome="CANNOT_SCREEN",
            statement="Cannot screen: the catalogue ingestion is stale, so the available element sets do not "
                      "support a screening verdict.",
            reasons=freshness["ingestion_reasons"] or ["Ingestion status is STALE."],
        )
        return result

    # 2. Sampled screen at the supplied states (no DB side effects: conn=None).
    report = await evaluate_launch_conjunctions(conn=None, timeline=timeline, catalog=in_orbit,
                                                threshold_km=BASE_RADIUS_KM)
    # When the screen is not possible, its reasons are shown with the verdict (not repeated as notes).
    if report.screenable:
        result["warnings"] = list(dict.fromkeys([*result["warnings"], *report.data_quality_warnings]))
    result["encounters_total"] = len(report.matches)
    result["encounters"] = [m.model_dump() for m in report.matches[:ENCOUNTER_LIST_CAP]]
    result["objects_screened"] = report.total_objects_scanned

    # 3. Verdict.
    if not report.screenable:
        result.update(outcome="CANNOT_SCREEN",
                      statement="Cannot screen: the available catalogue does not support a verdict for this trajectory.",
                      reasons=list(report.data_quality_warnings) or ["The catalogue could not be screened."])
    elif report.matches:
        m = report.matches[0]
        who = m.entity_name or f"NORAD {m.norad_id}"
        result.update(outcome="CLOSE_APPROACH",
                      statement=(f"Closest sampled approach {m.miss_distance_km:.2f} km to {who} (NORAD {m.norad_id}) "
                                 f"at t+{m.t_sec:g} s, inside the screening radius "
                                 f"(≥ {result['screening_radius_km_min']:.0f} km, wider for older element sets). "
                                 f"{len(report.matches)} object(s) inside the radius in total."),
                      reasons=[])
    else:
        result.update(outcome="CLEAR",
                      statement=(f"{CLEAR_STATEMENT} (supplied states at most {sampling['max_gap_s']:g} s apart; "
                                 f"screening radius ≥ {result['screening_radius_km_min']:.0f} km)."),
                      reasons=[])
    return result
