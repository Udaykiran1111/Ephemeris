"""
Ephemeris Plan Pillar - Pydantic Request & Response Schemas

Covers:
  - Trajectory building (LaunchPlanRequest / TrajectoryTimeline)
  - Conjunction screening (ConjunctionMatch / ConjunctionReport)
  - The V4 Pareto batch engine (MissionRequest / MasterBatchPlanResponse)
  - The "Machine" concept used by the Launch // Plan UI: a saved mission/
    vehicle configuration with a run history (batch runs + best-hour scans)
  - The 24h best-launch-hour scanner
  - PDF export request shapes
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
import math

from pydantic import BaseModel, Field, StrictBool, field_validator, model_validator


# ==========================================
# Trajectory
# ==========================================

class LaunchPlanRequest(BaseModel):
    name: str = Field(..., description="Name or identifier of the launch plan")
    launch_site_lat: float = Field(..., description="Launch site latitude in degrees (-90 to 90)")
    launch_site_lon: float = Field(..., description="Launch site longitude in degrees (-180 to 180)")
    target_apogee_km: float = Field(default=300.0, description="Informational target apogee in km (non-binding reference metadata)")
    target_perigee_km: float = Field(default=200.0, description="Informational target perigee in km (non-binding reference metadata)")
    target_inclination_deg: float = Field(default=28.5, description="Target orbital inclination in degrees")
    vehicle_class: str = Field(default="falcon9_leo", description="Vehicle profile key (e.g. 'falcon9_leo'), or a label for a custom vehicle when custom_stages is set")
    candidate_launch_time: datetime = Field(..., description="Target liftoff timestamp (UTC)")
    payload_mass_kg: float = Field(default=0.0, description="Payload mass in kg (affects upper stage burnout mass)")
    custom_stages: list["CustomVehicleStage"] | None = Field(
        default=None,
        description="If set, flies THIS stage stack instead of looking up vehicle_class in the reference table. "
        "Guidance is universal (physics-adaptive gravity turn) and needs no per-vehicle tuning, so any stage stack works.",
    )
    custom_cd_area_m2: float | None = Field(default=None, description="Cross-sectional drag area in m^2 for a custom vehicle; ignored for reference vehicles")
    provided_trajectory: "ProvidedTrajectory | None" = Field(
        default=None,
        description="Provided-trajectory V1. If set, this ephemeris is used directly with NO simulation at all, and takes priority "
        "over custom_stages/vehicle_class. Resulting TrajectoryTimeline.confidence is 'provided'.",
    )


class TrajectoryPoint(BaseModel):
    t_sec: float
    timestamp: str
    alt_km: float
    pos_eci: list[float]  # [x, y, z] in km
    vel_eci: list[float]  # [vx, vy, vz] in km/s
    perigee_km: float = Field(..., description="Osculating (instantaneous) perigee altitude if the engine cut off right now")
    apogee_km: float = Field(..., description="Osculating (instantaneous) apogee altitude if the engine cut off right now")
    stage_index: int = Field(..., description="0-based index of the currently-burning stage")


class TrajectoryEvent(BaseModel):
    label: str  # "LIFTOFF" | "MECO" | "STAGE-N-SEP" | "SECO" | "SECO / ORBIT INSERTION" | ...
    t_sec: float
    timestamp: str
    alt_km: float


class TrajectoryTimeline(BaseModel):
    plan_name: str
    vehicle_class: str
    liftoff_time: str
    duration_sec: float
    final_alt_km: float
    final_vel_kms: float
    achievable_perigee_km: float = Field(..., description="Actual physically achievable insertion perigee altitude in km")
    achievable_apogee_km: float = Field(..., description="Actual physically achievable insertion apogee altitude in km")
    termination_reason: str = Field(default="unknown", description="Why the burn ended: target_orbit_achieved | propellant_exhausted | max_time_exceeded | ground_impact")
    confidence: str = Field(
        default="approximate",
        description="Trajectory source confidence: 'validated' (Tier 1, hand-verified reference vehicle), "
        "'provided' (Tier 2, customer-supplied ephemeris, no simulation), or 'approximate' (Tier 3, "
        "universal physics-adaptive guidance on a custom or not-yet-validated vehicle). Conjunction "
        "screening widens its margin for 'approximate' trajectories.",
    )
    reference_frame: str | None = Field(
        default=None,
        description="Coordinate frame of provided states. V1 accepts TEME, the frame returned by the SGP4 catalogue propagator.",
    )
    source_reference_epoch_utc: str | None = Field(
        default=None,
        description="Customer-declared reference epoch for a provided trajectory; retained for provenance and never rewritten.",
    )
    time_convention: str | None = Field(
        default=None,
        description="Customer-declared time convention for a provided trajectory.",
    )
    data_quality_warnings: list[str] = Field(default_factory=list)
    events: list[TrajectoryEvent] = Field(default_factory=list, description="Mission event track: LIFTOFF, MECO, stage separations, SECO/insertion")
    points: list[TrajectoryPoint]


# ==========================================
# Conjunction screening
# ==========================================

class ConjunctionMatch(BaseModel):
    norad_id: int
    entity_name: str | None = None
    trajectory_timestamp: str
    t_sec: float
    miss_distance_km: float
    relative_velocity_km_s: float
    risk_level: str  # 'none' | 'low' | 'medium' | 'high'
    precedent_anomaly_count: int = 0
    fuse_case_escalated: bool = False
    tle_age_days: float | None = None
    screening_radius_km: float | None = None


class ConjunctionReport(BaseModel):
    plan_name: str
    candidate_launch_time: str
    total_objects_scanned: int
    conjunctions_found: int
    matches: list[ConjunctionMatch]
    screenable: bool = True
    data_quality_warnings: list[str] = Field(default_factory=list)
    catalog_objects_available: int = 0
    sampled_trajectory_points: int = 0
    # Per-object reasons a clear verdict is impossible (Step 8c-4). Additive; the
    # screenable flag and warnings above are unchanged.
    stale_norads: list[int] = Field(default_factory=list)
    future_epoch_norads: list[int] = Field(default_factory=list)
    unreadable_epoch_norads: list[int] = Field(default_factory=list)
    unpropagated_norads: list[int] = Field(default_factory=list)
    # radius-v3 (owner decision D5): objects whose position a public element set cannot bound.
    cannot_bound_norads: list[int] = Field(default_factory=list)
    radius_cap_norads: list[int] = Field(default_factory=list)


# ==========================================
# Custom (user-defined) vehicle stages
# ==========================================

class CustomVehicleStage(BaseModel):
    """
    One stage of a fully custom, user-defined vehicle. Nothing here is a
    tuning knob - these are the vehicle's own real physical properties.
    Ascent guidance is universal (a physics-adaptive gravity turn) and
    requires no additional per-vehicle parameters beyond these plus the
    vehicle's overall cross-sectional area (see MissionRequest.custom_cd_area_m2).
    """
    thrust_n: float = Field(..., gt=0.0, description="Stage thrust in Newtons (vacuum or sea-level average - see max_g note)")
    m_wet_kg: float = Field(..., gt=0.0, description="Stage mass at ignition, including its own propellant (excludes stages/payload above it)")
    m_dry_kg: float = Field(..., gt=0.0, description="Stage mass after its own propellant is spent (excludes stages/payload above it)")
    burn_time_s: float = Field(..., gt=0.0, description="Nominal burn duration in seconds - actual duration may extend if the stage's own max_g cap throttles it down")
    max_g: float = Field(default=4.0, gt=0.0, description="Maximum acceleration this stage's structure/payload can sustain, in g")


# ==========================================
# Tier 2 - Provided Trajectory (customer-supplied ephemeris)
# ==========================================

class ProvidedTrajectoryPoint(BaseModel):
    """One customer-supplied state vector. The parent envelope establishes its frame and time semantics."""
    t_sec: float = Field(..., ge=0.0, description="Seconds since reference_epoch_utc; the first point must be t_sec=0.")
    # These legacy names are retained for current API consumers. They do not
    # establish the frame: ProvidedTrajectory.reference_frame does that.
    pos_eci_km: tuple[float, float, float] = Field(..., description="Legacy field name; position [x, y, z] in declared reference_frame, km")
    vel_eci_kms: tuple[float, float, float] = Field(..., description="Legacy field name; velocity [vx, vy, vz] in declared reference_frame, km/s")

    @field_validator("t_sec")
    @classmethod
    def t_sec_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("t_sec must be finite")
        return value

    @field_validator("pos_eci_km", "vel_eci_kms")
    @classmethod
    def vector_must_be_finite(cls, value: tuple[float, float, float]) -> tuple[float, float, float]:
        if not all(math.isfinite(component) for component in value):
            raise ValueError("state-vector components must be finite numbers")
        return value


class ProvidedTrajectory(BaseModel):
    """
    V1 envelope for customer-supplied launch states.

    SGP4 returns TEME states, so V1 deliberately accepts only TEME.  A vague
    ``ECI`` label, GCRF, J2000, ITRF/ECEF, or an unspecified frame is rejected
    instead of applying an undocumented transformation.
    """

    reference_frame: Literal["TEME"] = Field(
        ...,
        description="Required SGP4-compatible frame. V1 accepts exactly 'TEME'; no frame conversion is applied.",
    )
    reference_epoch_utc: datetime = Field(
        ...,
        description="Timezone-aware UTC epoch associated with the first supplied state vector.",
    )
    time_convention: Literal["seconds_since_reference_epoch"] = Field(
        ...,
        description="Required convention for t_sec values.",
    )
    position_units: Literal["km"] = Field(..., description="Required position unit.")
    velocity_units: Literal["km/s"] = Field(..., description="Required velocity unit.")
    points: list[ProvidedTrajectoryPoint] = Field(..., min_length=2, description="Strictly increasing source state vectors.")
    synthetic: StrictBool = Field(
        default=False,
        description="Optional. true marks a made-up trajectory (not a real vehicle): every result, saved screen and "
        "export then carries 'SYNTHETIC TRAJECTORY — not a real vehicle'. OEM files set it with a COMMENT line "
        "whose first word is SYNTHETIC.",
    )

    @field_validator("reference_epoch_utc")
    @classmethod
    def reference_epoch_must_be_aware_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reference_epoch_utc must include a UTC offset (for example, 'Z')")
        if value.utcoffset().total_seconds() != 0:
            raise ValueError("reference_epoch_utc must be expressed in UTC (use a 'Z' suffix or +00:00)")
        return value

    @model_validator(mode="after")
    def validate_points(self) -> "ProvidedTrajectory":
        if self.points[0].t_sec != 0.0:
            raise ValueError("the first provided trajectory point must have t_sec=0")

        previous_t = -1.0
        for index, point in enumerate(self.points):
            if point.t_sec <= previous_t:
                raise ValueError(f"points[{index}].t_sec must be strictly increasing; duplicate or non-monotonic samples are not screenable")
            previous_t = point.t_sec

            radius_km = math.sqrt(sum(component * component for component in point.pos_eci_km))
            speed_km_s = math.sqrt(sum(component * component for component in point.vel_eci_kms))
            if radius_km < 6300.0 or radius_km > 100000.0:
                raise ValueError(f"points[{index}] has an unusable position magnitude ({radius_km:.3f} km)")
            if speed_km_s > 20.0:
                raise ValueError(f"points[{index}] has an unusable velocity magnitude ({speed_km_s:.3f} km/s)")
            if index and point.t_sec - self.points[index - 1].t_sec > 15.0:
                raise ValueError(
                    f"points[{index - 1}] to points[{index}] spans more than 15 seconds; V1 has no continuous-path interpolator, so this coverage cannot be screened"
                )
        return self


# ==========================================
# V4 - Mission / Machine configuration + Pareto batch engine
# ==========================================

class MissionRequest(BaseModel):
    """
    Customer mission objective + vehicle selection.

    This IS the "Machine" configuration payload the Launch // Plan UI's
    "+ New Machine" form collects - stored as-is inside a MachineRecord.
    """
    mission_name: str = Field(..., description="Mission identifier (e.g. 'EO-SAT Deployment')")
    payload_name: str = Field(default="Payload", description="Payload name")
    payload_mass_kg: float = Field(default=0.0, ge=0.0, description="Payload mass in kg")
    target_altitude_km: float = Field(default=500.0, gt=0.0, description="Target circular orbital altitude in km")
    target_inclination_deg: float = Field(default=28.5, ge=0.0, le=180.0, description="Target orbital inclination in degrees")
    vehicle_class: str = Field(default="falcon9_leo", description="Reference vehicle profile key, or a label for a custom vehicle when custom_stages is set")
    custom_stages: list[CustomVehicleStage] | None = Field(
        default=None,
        description="Fully custom vehicle definition - if set, this flies instead of any reference vehicle lookup. "
        "1 stage minimum. Guidance needs no per-vehicle tuning, so any real stage stack works.",
    )
    custom_cd_area_m2: float | None = Field(default=None, gt=0.0, description="Cross-sectional drag area in m^2 for a custom vehicle")
    provided_trajectory: ProvidedTrajectory | None = Field(
        default=None,
        description="Provided-trajectory V1: a customer-supplied TEME ephemeris flown with NO simulation, taking priority over "
        "custom_stages/vehicle_class. Every candidate in a batch reuses this same trajectory shifted to its "
        "own liftoff time; states are not transformed or otherwise modified.",
    )
    launch_site_lat: float = Field(default=28.562, ge=-90.0, le=90.0, description="Launch site latitude")
    launch_site_lon: float = Field(default=-80.577, ge=-180.0, le=180.0, description="Launch site longitude")
    launch_site_name: str = Field(default="Cape Canaveral SLC-40", description="Launch site name")
    candidate_launch_time: datetime = Field(..., description="Base launch time (UTC) - batch will vary around this")
    window_duration_hours: float = Field(default=4.0, gt=0.0, le=48.0, description="Total span of the candidate sweep in hours")
    num_candidates: int = Field(default=20, ge=8, le=32, description="Number of candidate liftoff times to evaluate")


class PlanScoreBreakdown(BaseModel):
    risk_penalty: float
    propellant_efficiency_score: float | None = None
    orbital_accuracy_penalty: float
    total_score: float


class EvaluatedPlanSummary(BaseModel):
    plan_id: str
    candidate_launch_time: str
    rank: int
    trajectory_confidence: str = Field(default="approximate", description="'validated' | 'provided' | 'approximate' - see TrajectoryTimeline.confidence")
    status: str  # "ACCEPTABLE" | "REJECTED"
    screening_outcome: Literal["CLEAR", "CLOSE_APPROACH", "CANNOT_SCREEN"] = Field(
        default="CANNOT_SCREEN",
        description="Screening verdict independent of the legacy plan status. Missing or unusable catalogue data is never CLEAR.",
    )
    scan_phase: Literal["hourly", "minute_rescan", "legacy"] = "legacy"
    data_quality_warnings: list[str] = Field(default_factory=list)
    rejection_reason: str = "NONE"
    rejection_detail: str = ""
    worst_miss_distance_km: float | None = None
    total_conjunctions: int
    high_risk_count: int
    medium_risk_count: int = 0
    low_risk_count: int = 0
    achieved_perigee_km: float
    achieved_apogee_km: float
    achieved_inclination_deg: float
    delta_v_margin_pct: float | None = None
    score_breakdown: PlanScoreBreakdown
    closest_object: ConjunctionMatch | None = None
    nearby_objects: list[ConjunctionMatch] = Field(default_factory=list, description="One closest sampled encounter per nearby NORAD object.")
    trajectory: TrajectoryTimeline | None = Field(
        default=None,
        description="Full ECI timeline for this candidate, populated when the UI needs to overlay this plan's ascent path.",
    )


class MasterBatchPlanResponse(BaseModel):
    batch_id: str
    mission_name: str
    vehicle_class: str
    total_simulated: int
    top_plans: list[EvaluatedPlanSummary]
    rejection_ledger: list[EvaluatedPlanSummary]
    generated_at: str


# ==========================================
# Best Launch Hour scanner (24h brute force)
# ==========================================

class BestHourEntry(BaseModel):
    hour_offset: int = Field(..., description="Hours after the machine's base candidate_launch_time")
    candidate_launch_time: str
    trajectory_confidence: str = Field(default="approximate", description="'validated' | 'provided' | 'approximate' - see TrajectoryTimeline.confidence")
    status: str  # "ACCEPTABLE" | "REJECTED"
    screening_outcome: Literal["CLEAR", "CLOSE_APPROACH", "CANNOT_SCREEN"] = "CANNOT_SCREEN"
    rejection_reason: str = "NONE"
    risk_score: float
    worst_miss_distance_km: float | None = None
    total_conjunctions: int
    high_risk_count: int
    medium_risk_count: int
    achieved_perigee_km: float
    achieved_apogee_km: float
    reasoning: str = Field(..., description="Human-readable explanation of why this hour scored the way it did")


class BestHourResult(BaseModel):
    run_id: str
    machine_id: str
    mission_name: str
    base_launch_time: str
    scanned_hours: int
    entries: list[BestHourEntry]
    best_entry: BestHourEntry | None
    summary: str
    generated_at: str


# ==========================================
# Machine (saved config) + run history
# ==========================================

class CreateMachineResponse(BaseModel):
    machine_id: str
    config: MissionRequest
    created_at: str


class BatchRunSummary(BaseModel):
    run_id: str
    created_at: str
    total_simulated: int
    top_plan_count: int
    rejected_count: int
    best_score: float | None = None
    included_best_hour_scan: bool = False


class BestHourRunSummary(BaseModel):
    run_id: str
    created_at: str
    best_hour_offset: int | None = None
    best_launch_time: str | None = None


class MachineSummary(BaseModel):
    """One row in the Launch // Plan history rail."""
    machine_id: str
    mission_name: str
    vehicle_class: str
    created_at: str
    last_run_at: str | None = None
    batch_run_count: int = 0
    best_hour_run_count: int = 0


class MachineDetail(BaseModel):
    machine_id: str
    config: MissionRequest
    created_at: str
    batch_runs: list[BatchRunSummary]
    best_hour_runs: list[BestHourRunSummary]


class RunBatchRequest(BaseModel):
    also_scan_best_hour: bool = Field(
        default=False,
        description="If true, also runs the 24h best-launch-hour brute-force scan alongside this batch, "
        "and its result is folded into the Machine PDF for this run.",
    )


class RunBatchResponse(BaseModel):
    batch_result: MasterBatchPlanResponse
    best_hour_result: BestHourResult | None = None


class StartBatchJobResponse(BaseModel):
    job_id: str
    machine_id: str
    total: int


class BatchJobStatus(BaseModel):
    job_id: str
    machine_id: str
    status: str  # "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED"
    total: int
    completed: int
    phase: str
    batch_result: MasterBatchPlanResponse | None = None
    best_hour_result: BestHourResult | None = None
    error: str | None = None
    created_at: str
    updated_at: str


# ==========================================
# PDF export requests
# ==========================================

class MachinePdfRequest(BaseModel):
    machine_id: str
    run_id: str | None = Field(default=None, description="Specific batch run; omit for the most recent run")


class PlanPdfRequest(BaseModel):
    machine_id: str
    run_id: str
    plan_ids: list[str] = Field(..., min_length=1, max_length=24, description="1 plan = single profile, 2+ = comparison report")
