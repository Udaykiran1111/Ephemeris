"""
Ephemeris Plan Pillar - Trajectory Builder

Wraps MultiStageAscentSimulator with reference vehicle profiles and builds a
full state-vector timeline.  Customer-provided trajectories are deliberately
handled separately: V1 accepts only TEME because that is the native SGP4
output frame used by the catalogue screen.  No undocumented frame conversion
is applied to those state vectors.
"""
import math
from datetime import datetime, timezone, timedelta
import numpy as np
from backend.plan.physics import MultiStageAscentSimulator, StageConfig, MU, R_EARTH
from backend.plan.models import LaunchPlanRequest, TrajectoryTimeline, TrajectoryPoint, TrajectoryEvent

REFERENCE_VEHICLES: dict[str, dict] = {
    "falcon9_leo": {
        "name": "Falcon 9 (LEO)",
        "source": "SpaceX Falcon 9 User's Guide (2021) / 9x Merlin 1D+ S1, 1x Merlin 1D Vac S2",
        "stages": [
            StageConfig(thrust_n=7_607_000.0, m_wet_kg=433_200.0, m_dry_kg=22_200.0, burn_time_s=154.0, max_g=4.0),
            StageConfig(thrust_n=981_000.0, m_wet_kg=127_000.0, m_dry_kg=4_000.0, burn_time_s=340.0, max_g=3.5),
        ],
        "cd_area_m2": 10.5,
        # Tier 1 - Validated Reference Vehicle. Verified: 20/20 candidates
        # reached genuine target_orbit_achieved insertion at a 300km target,
        # and 5/5 tested targets (250-800km) landed within 200km tolerance.
        "validated": True,
        "tuning": {
            "t_pitch_s": 12.0,
            "pitch_angle_deg": 2.5,
            "pitch_exponent": 0.45,
            "upper_stage_initial_elev_deg": 35.0,
            "upper_stage_elev_exponent": 0.55,
        },
    },
    "falcon9_gto": {
        "name": "Falcon 9 (GTO)",
        "source": "SpaceX Falcon 9 User's Guide / Heavy GTO Profile",
        "stages": [
            StageConfig(thrust_n=7_607_000.0, m_wet_kg=418_700.0, m_dry_kg=25_600.0, burn_time_s=162.0, max_g=4.0),
            StageConfig(thrust_n=981_000.0, m_wet_kg=111_500.0, m_dry_kg=10_000.0, burn_time_s=390.0, max_g=3.8),
        ],
        "cd_area_m2": 10.5,
        "validated": False,
    },
    "falcon_heavy": {
        "name": "Falcon Heavy",
        "source": "SpaceX Falcon Heavy User's Guide (27x Merlin 1D S1, 1x MVac S2)",
        "stages": [
            StageConfig(thrust_n=22_819_000.0, m_wet_kg=1_260_000.0, m_dry_kg=66_600.0, burn_time_s=140.0, max_g=4.2),
            StageConfig(thrust_n=981_000.0, m_wet_kg=127_000.0, m_dry_kg=15_000.0, burn_time_s=380.0, max_g=3.5),
        ],
        "cd_area_m2": 22.0,
        "validated": False,
    },
    "electron": {
        "name": "Electron",
        "source": "Rocket Lab Electron Payload User's Guide v6.5 (9x Rutherford S1, 1x Rutherford Vac S2)",
        "stages": [
            StageConfig(thrust_n=224_000.0, m_wet_kg=10_500.0, m_dry_kg=950.0, burn_time_s=150.0, max_g=4.0),
            StageConfig(thrust_n=25_800.0, m_wet_kg=2_100.0, m_dry_kg=250.0, burn_time_s=310.0, max_g=3.2),
        ],
        "cd_area_m2": 1.2,
        "validated": False,
    },
    "ariane62": {
        "name": "Ariane 62",
        "source": "Arianespace Ariane 6 User's Manual (Vulcain 2.1 + 2x P120C S1, Vinci S2)",
        "stages": [
            StageConfig(thrust_n=10_370_000.0, m_wet_kg=480_000.0, m_dry_kg=55_000.0, burn_time_s=135.0, max_g=4.0),
            StageConfig(thrust_n=180_000.0, m_wet_kg=35_000.0, m_dry_kg=4_500.0, burn_time_s=780.0, max_g=3.0),
        ],
        "cd_area_m2": 15.0,
        "validated": False,
    },
    "pslv_sso": {
        "name": "PSLV-SSO",
        "source": "ISRO PSLV Payload User's Manual (S139 + L40s, L37.5 S2, HPS3 S3, L2.5 S4)",
        "stages": [
            StageConfig(thrust_n=4_800_000.0, m_wet_kg=205_000.0, m_dry_kg=10_000.0, burn_time_s=110.0, max_g=4.2),
            StageConfig(thrust_n=800_000.0, m_wet_kg=42_000.0, m_dry_kg=4_500.0, burn_time_s=130.0, max_g=3.8),
            StageConfig(thrust_n=240_000.0, m_wet_kg=8_600.0, m_dry_kg=1_000.0, burn_time_s=112.0, max_g=3.5),
            StageConfig(thrust_n=15_000.0, m_wet_kg=2_900.0, m_dry_kg=900.0, burn_time_s=500.0, max_g=2.5),
        ],
        "cd_area_m2": 6.5,
        "validated": False,
    },
    "long_march_5": {
        "name": "Long March 5 (CZ-5)",
        "source": "CALT Long March 5 User's Manual (2x YF-77 Core + 8x YF-100 Boosters, 2x YF-75D S2)",
        "stages": [
            StageConfig(thrust_n=10_560_000.0, m_wet_kg=800_000.0, m_dry_kg=90_000.0, burn_time_s=170.0, max_g=4.0),
            StageConfig(thrust_n=176_000.0, m_wet_kg=32_000.0, m_dry_kg=3_800.0, burn_time_s=700.0, max_g=3.0),
        ],
        "cd_area_m2": 18.0,
        "validated": False,
    },
    "atlas_v_401": {
        "name": "Atlas V 401",
        "source": "ULA Atlas V Launch Services User's Guide (RD-180 S1, RL10C-1 Centaur S2)",
        "stages": [
            StageConfig(thrust_n=3_830_000.0, m_wet_kg=305_000.0, m_dry_kg=21_300.0, burn_time_s=253.0, max_g=4.0),
            StageConfig(thrust_n=99_200.0, m_wet_kg=23_100.0, m_dry_kg=2_300.0, burn_time_s=840.0, max_g=3.0),
        ],
        "cd_area_m2": 9.5,
        "validated": False,
    },
}

def _build_provided_trajectory_timeline(req: LaunchPlanRequest) -> TrajectoryTimeline:
    """
    Tier 2 - Provided Trajectory. No simulation at all: the customer's own
    ephemeris is retained as-is, with screening timestamps formed relative to
    candidate_launch_time.  The original reference epoch remains in the
    response as provenance; positions and velocities are never transformed or
    rewritten here.
    This is how real launch providers actually interact with a conjunction
    screening tool - they already know their own flight dynamics; the tool's
    job is comparing a known path against a known catalog, not guessing the
    path. Confidence is "provided" (not "validated") because we haven't
    verified the physics ourselves - we're trusting the input.
    """
    provided = req.provided_trajectory
    if provided is None:  # defensive: only called from build_trajectory when it exists
        raise ValueError("provided_trajectory is required for the provided-trajectory workflow")

    liftoff_dt = req.candidate_launch_time
    if liftoff_dt.tzinfo is None:
        liftoff_dt = liftoff_dt.replace(tzinfo=timezone.utc)

    points: list[TrajectoryPoint] = []
    prev_apogee_km = 0.0
    prev_perigee_km = 0.0
    for p in provided.points:
        pos = np.array(p.pos_eci_km, dtype=float)
        vel = np.array(p.vel_eci_kms, dtype=float)
        r = float(np.linalg.norm(pos))
        v = float(np.linalg.norm(vel))
        alt_km = max(r - R_EARTH, 0.0)

        energy = 0.5 * v * v - MU / max(r, 1.0)
        if energy < 0:
            sma = -MU / (2.0 * energy)
            h_vec = np.cross(pos, vel)
            ecc = math.sqrt(max(0.0, 1.0 + (2.0 * energy * np.dot(h_vec, h_vec)) / (MU * MU)))
            perigee_km = sma * (1.0 - ecc) - R_EARTH
            apogee_km = sma * (1.0 + ecc) - R_EARTH
        else:
            perigee_km, apogee_km = -R_EARTH, 99999.0
        prev_apogee_km, prev_perigee_km = apogee_km, perigee_km

        points.append(
            TrajectoryPoint(
                t_sec=p.t_sec,
                timestamp=(liftoff_dt + timedelta(seconds=p.t_sec)).isoformat(),
                alt_km=alt_km,
                pos_eci=list(p.pos_eci_km),
                vel_eci=list(p.vel_eci_kms),
                perigee_km=perigee_km,
                apogee_km=apogee_km,
                stage_index=0,
            )
        )

    last = points[-1]
    final_vel = float(np.linalg.norm(last.vel_eci))
    events = [
        TrajectoryEvent(label="LIFTOFF", t_sec=points[0].t_sec, timestamp=points[0].timestamp, alt_km=points[0].alt_km),
        TrajectoryEvent(label="PROVIDED TRAJECTORY END", t_sec=last.t_sec, timestamp=last.timestamp, alt_km=last.alt_km),
    ]

    return TrajectoryTimeline(
        plan_name=req.name,
        vehicle_class=req.vehicle_class,
        liftoff_time=liftoff_dt.isoformat(),
        duration_sec=last.t_sec,
        final_alt_km=last.alt_km,
        final_vel_kms=final_vel,
        achievable_perigee_km=prev_perigee_km,
        achievable_apogee_km=prev_apogee_km,
        termination_reason="provided",
        confidence="provided",
        reference_frame=provided.reference_frame,
        source_reference_epoch_utc=provided.reference_epoch_utc.isoformat(),
        time_convention=provided.time_convention,
        data_quality_warnings=[
            "Customer state vectors are screened as supplied; no independent trajectory validation or frame conversion was performed.",
            "Candidate launch times shift only the screening timestamps. The supplied positions and velocities are not rotated, regenerated, or otherwise modified for each candidate.",
            "Closest approaches are evaluated at the supplied trajectory samples; V1 does not derive a continuous-time minimum between samples.",
        ],
        events=events,
        points=points,
    )


def build_trajectory(req: LaunchPlanRequest) -> TrajectoryTimeline:
    """
    Builds a time-stamped array of state vectors from liftoff to orbital
    insertion - dispatching across the three trajectory-source tiers:

      Tier 2 (provided_trajectory set) - no simulation, customer's own
          ephemeris used directly. confidence="provided".
      Tier 3 (custom_stages set) - universal physics-adaptive guidance on a
          fully custom vehicle. confidence="approximate".
      Tier 1 or fallback (vehicle_class lookup) - TUNED guidance if the
          vehicle is marked validated=True in REFERENCE_VEHICLES
          (confidence="validated"), otherwise the same universal guidance
          used for custom vehicles (confidence="approximate") - honest about
          the fact that most reference vehicles haven't been individually
          hardened yet.
    """
    if req.provided_trajectory is not None:
        return _build_provided_trajectory_timeline(req)

    target_alt_km = (req.target_apogee_km + req.target_perigee_km) / 2.0
    payload_mass = getattr(req, "payload_mass_kg", 0.0) or 0.0

    if req.custom_stages:
        stages = [
            StageConfig(thrust_n=s.thrust_n, m_wet_kg=s.m_wet_kg, m_dry_kg=s.m_dry_kg, burn_time_s=s.burn_time_s, max_g=s.max_g)
            for s in req.custom_stages
        ]
        cd_area_m2 = req.custom_cd_area_m2 or 10.5
        tuning_params = None  # Tier 3 is always universal guidance - there is nothing to look up for a custom vehicle
        confidence = "approximate"
        if target_alt_km <= 0.0:
            target_alt_km = 500.0
    else:
        vehicle_key = req.vehicle_class.lower()
        if vehicle_key not in REFERENCE_VEHICLES:
            vehicle_key = "falcon9_leo"
        spec = REFERENCE_VEHICLES[vehicle_key]
        stages = spec["stages"]
        cd_area_m2 = spec["cd_area_m2"]
        is_validated = spec.get("validated", False)
        tuning_params = spec.get("tuning") if is_validated else None
        confidence = "validated" if is_validated else "approximate"
        if target_alt_km <= 0.0:
            target_alt_km = 600.0 if vehicle_key == "pslv_sso" else 300.0

    sim = MultiStageAscentSimulator(
        lat_deg=req.launch_site_lat,
        lon_deg=req.launch_site_lon,
        target_inc_deg=req.target_inclination_deg,
        stages=stages,
        cd_area_m2=cd_area_m2,
        target_alt_km=target_alt_km,
        payload_mass_kg=payload_mass,
        tuning_params=tuning_params,
    )

    raw_trajectory = sim.simulate(dt_s=1.0)

    liftoff_dt = req.candidate_launch_time
    if liftoff_dt.tzinfo is None:
        liftoff_dt = liftoff_dt.replace(tzinfo=timezone.utc)

    points: list[TrajectoryPoint] = []
    for t_sec, state, alt_km, perigee_km, apogee_km, stage_index in raw_trajectory:
        t_dt = liftoff_dt + timedelta(seconds=t_sec)
        pos_eci = [float(state[0]), float(state[1]), float(state[2])]
        vel_eci = [float(state[3]), float(state[4]), float(state[5])]

        points.append(
            TrajectoryPoint(
                t_sec=t_sec,
                timestamp=t_dt.isoformat(),
                alt_km=float(alt_km),
                pos_eci=pos_eci,
                vel_eci=vel_eci,
                perigee_km=float(perigee_km),
                apogee_km=float(apogee_km),
                stage_index=int(stage_index),
            )
        )

    events = [
        TrajectoryEvent(
            label=e["label"],
            t_sec=e["t_sec"],
            timestamp=(liftoff_dt + timedelta(seconds=e["t_sec"])).isoformat(),
            alt_km=e["alt_km"],
        )
        for e in getattr(sim, "stage_events", [])
    ]
    termination_reason = getattr(sim, "last_termination_reason", "unknown")

    t_end, state_end, alt_end, _pk, _ak, _si = raw_trajectory[-1]
    vel_end = float(np.linalg.norm(state_end[3:6]))

    MU = 398600.4418
    R_EARTH = 6378.137
    r_vec = np.array(state_end[0:3], dtype=float)
    v_vec = np.array(state_end[3:6], dtype=float)
    r_mag = np.linalg.norm(r_vec)
    v_mag = np.linalg.norm(v_vec)
    eps = (v_mag**2)/2.0 - MU/r_mag
    a = -MU / (2.0 * eps)
    e_vec = (1.0 / MU) * ((v_mag**2 - MU/r_mag)*r_vec - np.dot(r_vec, v_vec)*v_vec)
    e = np.linalg.norm(e_vec)

    achievable_perigee = float(a * (1.0 - e) - R_EARTH)
    achievable_apogee = float(a * (1.0 + e) - R_EARTH)

    return TrajectoryTimeline(
        plan_name=req.name,
        vehicle_class=req.vehicle_class,
        liftoff_time=liftoff_dt.isoformat(),
        duration_sec=float(t_end),
        final_alt_km=float(alt_end),
        final_vel_kms=vel_end,
        achievable_perigee_km=achievable_perigee,
        achievable_apogee_km=achievable_apogee,
        termination_reason=termination_reason,
        confidence=confidence,
        events=events,
        points=points,
    )
