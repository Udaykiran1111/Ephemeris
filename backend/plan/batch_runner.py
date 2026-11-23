"""
Ephemeris Plan Pillar - Adaptive Batch Sweeper (V4 Pareto Engine)

Evaluates launch-time candidates through the trajectory + conjunction
pipeline. The Provided Trajectory V1 flow enumerates an hourly window, but an
absolute ephemeris is screenable only at its declared reference epoch; it does
not create physically unvalidated minute-level retargeted trajectories.
Legacy vehicle tiers keep their evenly-spaced sweep.

Because launch site, vehicle, and target orbit are fixed across a single
sweep, the ascent physics (achieved orbit, propellant usage) is essentially
identical for every candidate in the window - the ONLY thing that genuinely
varies between candidates is which catalog objects happen to be nearby at
that moment. Ranking is therefore driven primarily by conjunction risk, with
orbital-accuracy and propellant-margin penalties acting as physically honest
tie-breakers rather than the primary discriminator. This matches how an
actual launch window trade study behaves.
"""
import math
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Callable

from backend.plan.models import (
    MissionRequest,
    LaunchPlanRequest,
    MasterBatchPlanResponse,
    EvaluatedPlanSummary,
    PlanScoreBreakdown,
    ConjunctionReport,
)
from backend.plan.trajectory import build_trajectory, REFERENCE_VEHICLES
from backend.plan.conjunction import evaluate_launch_conjunctions, fetch_catalog_tles
from backend.plan.mission import TerminalOrbit, RejectionReason

MU = 398600.4418  # km^3/s^2

# Documented, honest approximation: combined gravity + aerodynamic drag
# losses for a conceptual-design-level two/multi-stage LEO launch vehicle.
# This is a commonly cited conceptual-sizing ballpark (not a per-vehicle
# computed loss), used only to produce a defensible propellant-margin
# tie-breaker - it is NOT a substitute for an actual 6-DOF loss budget.
ASSUMED_GRAVITY_DRAG_LOSS_KMS = 1.5

# Hard-rejection tolerances
ALTITUDE_TOLERANCE_KM = 200.0
INCLINATION_TOLERANCE_DEG = 5.0
FINE_RESCAN_HALF_WIDTH_MINUTES = 10


def _terminal_orbit_for(timeline) -> TerminalOrbit:
    """Computes osculating terminal orbit elements (incl. true inclination) from the last timeline point."""
    import numpy as np

    last = timeline.points[-1]
    pos = np.array(last.pos_eci, dtype=float)
    vel = np.array(last.vel_eci, dtype=float)
    return TerminalOrbit.from_state_vector(pos, vel)


def estimate_vehicle_ideal_dv_kms(vehicle_key: str, payload_mass_kg: float, custom_stages: list | None = None) -> float:
    """
    Total ideal delta-v capability via the textbook multistage Tsiolkovsky
    rocket equation, using each stage's OWN propellant mass flow (payload and
    upper stages ride along as inert mass on lower stages, exactly as a real
    stack behaves). This is independent of the ascent simulator's own
    (simplified) internal mass bookkeeping - it's a standalone, exact
    application of the rocket equation to the vehicle's stage specs, used
    purely as a scoring input. Works identically for a reference vehicle or a
    fully custom one - custom_stages, if given, is used directly instead of
    a REFERENCE_VEHICLES lookup (a custom vehicle's own physical stage specs
    ARE its own ideal delta-v; there's nothing vehicle-specific to look up).
    """
    if custom_stages:
        stages = custom_stages  # CustomVehicleStage already exposes thrust_n/m_wet_kg/m_dry_kg/burn_time_s
    else:
        spec = REFERENCE_VEHICLES.get(vehicle_key.lower(), REFERENCE_VEHICLES["falcon9_leo"])
        stages = spec["stages"]
    n = len(stages)

    total_dv_kms = 0.0
    for i in range(n):
        own_prop_kg = stages[i].m_wet_kg - stages[i].m_dry_kg
        mdot_kg_s = own_prop_kg / max(stages[i].burn_time_s, 1.0)
        ve_km_s = (stages[i].thrust_n / max(mdot_kg_s, 1e-6)) / 1000.0  # N / (kg/s) = m/s -> /1000 = km/s

        # Everything from stage i upward (its own wet mass + all stages above + payload)
        m0 = payload_mass_kg + sum(s.m_wet_kg for s in stages[i:])
        mf = m0 - own_prop_kg
        if mf <= 0:
            continue
        total_dv_kms += ve_km_s * math.log(m0 / mf)

    return total_dv_kms


def estimate_delta_v_margin_pct(vehicle_key: str, payload_mass_kg: float, target_altitude_km: float, custom_stages: list | None = None) -> float:
    """
    Margin = (vehicle's ideal delta-v capability - the delta-v realistically
    required to reach the target circular orbit) / capability, clipped to
    [0, 100]. The "required" side is exact vis-viva circular velocity plus
    a documented conceptual-design loss assumption (see
    ASSUMED_GRAVITY_DRAG_LOSS_KMS) - treat this as a directional
    sizing indicator, not a precise flight-software delta-v budget.
    """
    ideal_dv = estimate_vehicle_ideal_dv_kms(vehicle_key, payload_mass_kg, custom_stages)
    if ideal_dv <= 0:
        return 0.0

    r_target = 6378.137 + target_altitude_km
    v_circ_target_kms = math.sqrt(MU / r_target)
    required_dv_kms = v_circ_target_kms + ASSUMED_GRAVITY_DRAG_LOSS_KMS

    margin_pct = 100.0 * (ideal_dv - required_dv_kms) / ideal_dv
    return max(0.0, min(100.0, margin_pct))


def _score_conjunction_risk(matches) -> float:
    """Medium/low risk conjunction penalty (high-risk is a hard rejection, scored separately)."""
    return sum(20.0 for m in matches if m.risk_level == "medium") + sum(5.0 for m in matches if m.risk_level == "low")


async def _evaluate_single_candidate_async(
    plan_id: str,
    req: MissionRequest,
    candidate_dt: datetime,
    catalog: list[dict],
    conn: Any = None,
    scan_phase: str = "legacy",
) -> EvaluatedPlanSummary:
    plan_req = LaunchPlanRequest(
        name=f"{req.mission_name}_{plan_id}",
        launch_site_lat=req.launch_site_lat,
        launch_site_lon=req.launch_site_lon,
        target_apogee_km=req.target_altitude_km,
        target_perigee_km=req.target_altitude_km,
        target_inclination_deg=req.target_inclination_deg,
        vehicle_class=req.vehicle_class,
        candidate_launch_time=candidate_dt,
        payload_mass_kg=req.payload_mass_kg,
        custom_stages=req.custom_stages,
        custom_cd_area_m2=req.custom_cd_area_m2,
        provided_trajectory=req.provided_trajectory,
    )

    timeline = build_trajectory(plan_req)
    orbit = _terminal_orbit_for(timeline)
    if req.provided_trajectory is not None and candidate_dt != req.provided_trajectory.reference_epoch_utc:
        # A single absolute TEME ephemeris cannot be repurposed as a new
        # physical launch trajectory merely by relabelling its timestamps.
        # Do not propagate the catalogue or rank this candidate until the
        # caller supplies a launch-time-parameterized trajectory model or an
        # independently generated ephemeris for this candidate.
        report = ConjunctionReport(
            plan_name=timeline.plan_name,
            candidate_launch_time=timeline.liftoff_time,
            total_objects_scanned=0,
            conjunctions_found=0,
            matches=[],
            screenable=False,
            data_quality_warnings=[
                "Candidate liftoff differs from the supplied trajectory reference epoch. A single absolute TEME state sequence cannot establish a physically valid alternative launch trajectory; this candidate was not screened."
            ],
            catalog_objects_available=len(catalog),
            sampled_trajectory_points=0,
        )
    else:
        report = await evaluate_launch_conjunctions(conn=conn, timeline=timeline, catalog=catalog, threshold_km=50.0)

    return _build_summary(plan_id, req, candidate_dt, timeline, orbit, report, scan_phase=scan_phase)


def _build_summary(plan_id, req: MissionRequest, candidate_dt, timeline, orbit: TerminalOrbit, report, scan_phase: str = "legacy") -> EvaluatedPlanSummary:
    high_risk = [m for m in report.matches if m.risk_level == "high"]
    medium_risk = [m for m in report.matches if m.risk_level == "medium"]
    low_risk = [m for m in report.matches if m.risk_level == "low"]
    worst_miss = min((m.miss_distance_km for m in report.matches), default=None)
    closest_match = report.matches[0] if report.matches else None

    status = "ACCEPTABLE"
    rejection_reason = RejectionReason.NONE.value
    rejection_detail = ""
    screening_outcome = "CLEAR"
    data_quality_warnings = list(dict.fromkeys([*timeline.data_quality_warnings, *report.data_quality_warnings]))

    if not report.screenable:
        status = "REJECTED"
        screening_outcome = "CANNOT_SCREEN"
        rejection_reason = RejectionReason.CANNOT_SCREEN.value
        rejection_detail = "; ".join(report.data_quality_warnings) or "The catalogue could not be screened."
    elif high_risk:
        status = "REJECTED"
        screening_outcome = "CLOSE_APPROACH"
        rejection_reason = RejectionReason.HIGH_RISK_CONJUNCTION.value
        cm = min(high_risk, key=lambda m: m.miss_distance_km)
        obj_name = cm.entity_name or f"NORAD-{cm.norad_id}"
        rejection_detail = (
            f"High-risk conjunction (< 5.0 km threshold): miss distance {cm.miss_distance_km:.2f} km "
            f"with {obj_name} (NORAD {cm.norad_id}) at relative velocity {cm.relative_velocity_km_s:.2f} km/s."
        )
    elif report.matches:
        screening_outcome = "CLOSE_APPROACH"

    # A provided ephemeris is not a vehicle simulation.  Its terminal orbit
    # is exposed for visualization only, not used to manufacture a launch
    # vehicle, mission-accuracy, or propellant verdict.
    if status == "ACCEPTABLE" and timeline.confidence != "provided" and orbit.perigee_km <= 0.0:
        status = "REJECTED"
        rejection_reason = RejectionReason.SUBORBITAL_TRAJECTORY.value
        rejection_detail = (
            f"Suborbital trajectory: achieved perigee is {orbit.perigee_km:.1f} km "
            f"(apogee: {orbit.apogee_km:.1f} km)."
        )
    elif status == "ACCEPTABLE" and timeline.confidence != "provided":
        alt_delta = abs(orbit.apogee_km - req.target_altitude_km)
        inc_delta = abs(orbit.inclination_deg - req.target_inclination_deg)
        alt_ok = alt_delta < ALTITUDE_TOLERANCE_KM
        inc_ok = inc_delta < INCLINATION_TOLERANCE_DEG
        if not (alt_ok and inc_ok):
            status = "REJECTED"
            rejection_reason = RejectionReason.MISSION_REQUIREMENT_NOT_MET.value
            reasons = []
            if not alt_ok:
                reasons.append(f"apogee delta {alt_delta:.1f} km exceeds {ALTITUDE_TOLERANCE_KM:.0f} km tolerance")
            if not inc_ok:
                reasons.append(f"inclination delta {inc_delta:.1f}\u00b0 exceeds {INCLINATION_TOLERANCE_DEG:.0f}\u00b0 tolerance")
            rejection_detail = "Mission requirements not met: " + "; ".join(reasons) + "."

    dv_margin_pct = None if timeline.confidence == "provided" else estimate_delta_v_margin_pct(
        req.vehicle_class, req.payload_mass_kg, req.target_altitude_km, req.custom_stages
    )

    if status == "ACCEPTABLE":
        risk_pen = _score_conjunction_risk(report.matches)
        if timeline.confidence == "provided":
            req_penalty = 0.0
            propellant_pen = 0.0
        else:
            alt_delta = abs(orbit.apogee_km - req.target_altitude_km)
            inc_delta = abs(orbit.inclination_deg - req.target_inclination_deg)
            req_penalty = alt_delta * 0.1 + inc_delta * 2.0
            propellant_pen = (100.0 - (dv_margin_pct or 0.0)) * 0.2
        total_score = round(risk_pen + req_penalty + propellant_pen, 2)
    else:
        risk_pen = 99999.0
        req_penalty = 0.0
        total_score = 99999.0

    return EvaluatedPlanSummary(
        plan_id=plan_id,
        candidate_launch_time=candidate_dt.isoformat(),
        rank=0,
        trajectory_confidence=timeline.confidence,
        status=status,
        screening_outcome=screening_outcome,
        scan_phase=scan_phase,
        data_quality_warnings=data_quality_warnings,
        rejection_reason=rejection_reason,
        rejection_detail=rejection_detail,
        worst_miss_distance_km=round(worst_miss, 2) if worst_miss is not None else None,
        total_conjunctions=len(report.matches),
        high_risk_count=len(high_risk),
        medium_risk_count=len(medium_risk),
        low_risk_count=len(low_risk),
        achieved_perigee_km=round(orbit.perigee_km, 1),
        achieved_apogee_km=round(orbit.apogee_km, 1),
        achieved_inclination_deg=round(orbit.inclination_deg, 2),
        delta_v_margin_pct=round(dv_margin_pct, 1) if dv_margin_pct is not None else None,
        score_breakdown=PlanScoreBreakdown(
            risk_penalty=round(risk_pen, 2),
            propellant_efficiency_score=round(dv_margin_pct, 2) if dv_margin_pct is not None else None,
            orbital_accuracy_penalty=round(req_penalty, 2),
            total_score=total_score,
        ),
        closest_object=closest_match,
        nearby_objects=report.matches,
        trajectory=timeline,
    )


def generate_candidate_times(base_dt: datetime, window_duration_hours: float, num_candidates: int) -> list[datetime]:
    if base_dt.tzinfo is None:
        base_dt = base_dt.replace(tzinfo=timezone.utc)
    num_candidates = max(1, num_candidates)
    step_minutes = (window_duration_hours * 60.0) / num_candidates
    return [base_dt + timedelta(minutes=i * step_minutes) for i in range(num_candidates)]


def generate_hourly_candidate_times(base_dt: datetime, window_duration_hours: float) -> list[datetime]:
    """Inclusive hourly sweep for the Provided Trajectory V1 launch window."""
    if base_dt.tzinfo is None:
        base_dt = base_dt.replace(tzinfo=timezone.utc)
    end_dt = base_dt + timedelta(hours=window_duration_hours)
    candidates = [base_dt + timedelta(hours=hour) for hour in range(int(math.floor(window_duration_hours)) + 1)]
    if candidates[-1] != end_dt:
        candidates.append(end_dt)
    return candidates


def _select_rescan_centers(hourly: list[EvaluatedPlanSummary]) -> list[datetime]:
    """Choose one best and, if different, one riskiest screenable hourly candidate."""
    screenable = [plan for plan in hourly if plan.screening_outcome != "CANNOT_SCREEN"]
    if not screenable:
        return []

    best = min(
        screenable,
        key=lambda plan: (plan.score_breakdown.total_score, -(plan.worst_miss_distance_km or 0.0)),
    )
    centers = [datetime.fromisoformat(best.candidate_launch_time)]

    risky = [plan for plan in screenable if plan.closest_object is not None]
    if risky:
        closest = min(risky, key=lambda plan: plan.worst_miss_distance_km if plan.worst_miss_distance_km is not None else float("inf"))
        closest_dt = datetime.fromisoformat(closest.candidate_launch_time)
        if closest_dt not in centers:
            centers.append(closest_dt)
    return centers


def generate_minute_rescan_times(
    centers: list[datetime],
    window_start: datetime,
    window_duration_hours: float,
    existing_times: list[datetime],
) -> list[datetime]:
    """One-minute candidates in a bounded window around meaningful hourly intervals."""
    if window_start.tzinfo is None:
        window_start = window_start.replace(tzinfo=timezone.utc)
    window_end = window_start + timedelta(hours=window_duration_hours)
    known = set(existing_times)
    candidates: list[datetime] = []
    for center in centers:
        for offset_minutes in range(-FINE_RESCAN_HALF_WIDTH_MINUTES, FINE_RESCAN_HALF_WIDTH_MINUTES + 1):
            candidate = center + timedelta(minutes=offset_minutes)
            if window_start <= candidate <= window_end and candidate not in known:
                candidates.append(candidate)
                known.add(candidate)
    return sorted(candidates)


def estimate_batch_candidate_count(req: MissionRequest) -> int:
    """Initial job size; supplied absolute trajectories currently allow only epoch-matched candidates."""
    if req.provided_trajectory is None:
        return req.num_candidates
    return len(generate_hourly_candidate_times(req.candidate_launch_time, req.window_duration_hours))


async def execute_adaptive_batch(
    conn: Any,
    req: MissionRequest,
    catalog: list[dict] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> MasterBatchPlanResponse:
    """
    Runs the full candidate sweep and returns the Pareto top-5 + rejection ledger.

    on_progress(completed, total, phase), if given, is called after each
    candidate finishes - used by routes.py to stream real progress to the UI
    instead of a fake percentage. Never required for correctness; purely an
    observability hook.
    """
    batch_id = f"BATCH-{uuid.uuid4().hex[:8].upper()}"

    if catalog is None:
        catalog = await fetch_catalog_tles(conn)

    evaluated: list[EvaluatedPlanSummary] = []
    if req.provided_trajectory is not None:
        hourly_dts = generate_hourly_candidate_times(req.candidate_launch_time, req.window_duration_hours)
        provisional_total = estimate_batch_candidate_count(req)
        for idx, dt in enumerate(hourly_dts):
            plan_id = f"HOURLY-{idx + 1:02d}"
            summary = await _evaluate_single_candidate_async(plan_id, req, dt, catalog, conn, scan_phase="hourly")
            evaluated.append(summary)
            if on_progress:
                on_progress(idx + 1, provisional_total, f"Hourly sweep: {plan_id} ({idx + 1}/{len(hourly_dts)})")

        # A one-minute candidate would necessarily differ from the single
        # supplied absolute ephemeris epoch. Do not manufacture a retargeted
        # trajectory merely to populate a finer scan.
        fine_dts: list[datetime] = []
        total = len(hourly_dts) + len(fine_dts)
        for fine_index, dt in enumerate(fine_dts):
            plan_id = f"MINUTE-{fine_index + 1:02d}"
            summary = await _evaluate_single_candidate_async(plan_id, req, dt, catalog, conn, scan_phase="minute_rescan")
            evaluated.append(summary)
            completed = len(hourly_dts) + fine_index + 1
            if on_progress:
                on_progress(completed, total, f"Minute rescan: {plan_id} ({fine_index + 1}/{len(fine_dts)})")
    else:
        candidate_dts = generate_candidate_times(req.candidate_launch_time, req.window_duration_hours, req.num_candidates)
        total = len(candidate_dts)
        for idx, dt in enumerate(candidate_dts):
            plan_id = f"PLAN-{idx + 1:02d}"
            summary = await _evaluate_single_candidate_async(plan_id, req, dt, catalog, conn)
            evaluated.append(summary)
            if on_progress:
                on_progress(idx + 1, total, f"Evaluated {plan_id} ({idx + 1}/{total})")

    acceptable = [p for p in evaluated if p.status == "ACCEPTABLE"]
    rejected = [p for p in evaluated if p.status == "REJECTED"]

    acceptable.sort(key=lambda p: (p.score_breakdown.total_score, -(p.worst_miss_distance_km or 0.0)))
    for rank_idx, plan in enumerate(acceptable):
        plan.rank = rank_idx + 1

    top_plans = acceptable[:5]
    rejection_ledger = rejected + acceptable[5:]

    return MasterBatchPlanResponse(
        batch_id=batch_id,
        mission_name=req.mission_name,
        vehicle_class=req.vehicle_class,
        total_simulated=len(evaluated),
        top_plans=top_plans,
        rejection_ledger=rejection_ledger,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
