"""
Ephemeris Plan Pillar — Mission & Simulation Domain Models

Defines the core domain concepts:
- Mission: a customer's payload deployment objective
- SimulationBatch: a set of candidate trajectory simulations for a mission
- Simulation: one candidate trajectory with conjunction analysis and scoring

Kept as the canonical source of TerminalOrbit (osculating orbital elements
from a terminal state vector) and RejectionReason - both are reused directly
by backend.plan.batch_runner's V4 Pareto engine rather than reimplemented.
"""
import uuid
import math
import numpy as np
from datetime import datetime, timezone
from dataclasses import dataclass, field
from enum import Enum

from backend.plan.physics import MU, R_EARTH


class SimulationStatus(str, Enum):
    ACCEPTABLE = "ACCEPTABLE"
    REJECTED = "REJECTED"


class RejectionReason(str, Enum):
    HIGH_RISK_CONJUNCTION = "HIGH_RISK_CONJUNCTION"
    CANNOT_SCREEN = "CANNOT_SCREEN"
    MISSION_REQUIREMENT_NOT_MET = "MISSION_REQUIREMENT_NOT_MET"
    SUBORBITAL_TRAJECTORY = "SUBORBITAL_TRAJECTORY"
    NONE = "NONE"


class BatchStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class TerminalOrbit:
    """Orbital parameters computed from terminal state vector via vis-viva."""
    perigee_km: float
    apogee_km: float
    eccentricity: float
    semi_major_axis_km: float
    inclination_deg: float
    altitude_km: float
    velocity_kms: float

    @staticmethod
    def from_state_vector(pos: np.ndarray, vel: np.ndarray) -> "TerminalOrbit":
        """Compute osculating orbital elements from ECI state vector."""
        r = np.linalg.norm(pos)
        v = np.linalg.norm(vel)
        alt_km = r - R_EARTH

        # Specific orbital energy
        energy = 0.5 * v * v - MU / r

        # Angular momentum
        h_vec = np.cross(pos, vel)
        h_mag = np.linalg.norm(h_vec)

        # Inclination
        inc_rad = math.acos(max(-1.0, min(1.0, h_vec[2] / max(h_mag, 1e-10))))
        inc_deg = math.degrees(inc_rad)

        if energy >= 0:
            # Hyperbolic or parabolic — not a bound orbit
            return TerminalOrbit(
                perigee_km=-R_EARTH,
                apogee_km=99999.0,
                eccentricity=1.0,
                semi_major_axis_km=0.0,
                inclination_deg=inc_deg,
                altitude_km=alt_km,
                velocity_kms=v,
            )

        sma = -MU / (2.0 * energy)
        ecc = math.sqrt(max(0.0, 1.0 + (2.0 * energy * h_mag * h_mag) / (MU * MU)))
        perigee_km = sma * (1.0 - ecc) - R_EARTH
        apogee_km = sma * (1.0 + ecc) - R_EARTH

        return TerminalOrbit(
            perigee_km=perigee_km,
            apogee_km=apogee_km,
            eccentricity=ecc,
            semi_major_axis_km=sma,
            inclination_deg=inc_deg,
            altitude_km=alt_km,
            velocity_kms=v,
        )


@dataclass
class SimulationParameters:
    """The exact parameters used to run one trajectory simulation."""
    launch_site_lat: float
    launch_site_lon: float
    target_inclination_deg: float
    vehicle_class: str
    candidate_launch_time: str  # ISO 8601
    pitch_angle_deg: float
    pitch_exponent: float
    payload_mass_kg: float = 0.0  # Informational only — not modeled in physics


@dataclass
class ConjunctionSummary:
    """Summary of conjunction analysis for a single simulation."""
    total_objects_scanned: int = 0
    conjunctions_found: int = 0
    min_miss_distance_km: float = 99999.0
    closest_object_norad: int | None = None
    closest_object_name: str | None = None
    max_relative_velocity_kms: float = 0.0
    high_risk_count: int = 0
    medium_risk_count: int = 0
    low_risk_count: int = 0


@dataclass
class MissionRequirementCheck:
    """Compares achieved orbit against mission requirements."""
    target_altitude_km: float
    target_inclination_deg: float
    achieved_perigee_km: float
    achieved_apogee_km: float
    achieved_inclination_deg: float
    altitude_met: bool = False
    inclination_met: bool = False
    overall_met: bool = False
    reason: str = ""

    @staticmethod
    def evaluate(
        target_alt_km: float,
        target_inc_deg: float,
        orbit: TerminalOrbit,
        alt_tolerance_km: float = 200.0,
        inc_tolerance_deg: float = 5.0,
    ) -> "MissionRequirementCheck":
        """Check if achieved orbit satisfies mission requirements."""
        # Altitude check: perigee must be positive and apogee within tolerance of target
        alt_met = orbit.perigee_km > 0 and abs(orbit.apogee_km - target_alt_km) < alt_tolerance_km
        inc_met = abs(orbit.inclination_deg - target_inc_deg) < inc_tolerance_deg

        overall = alt_met and inc_met
        reasons = []
        if not alt_met:
            if orbit.perigee_km <= 0:
                reasons.append(f"Suborbital perigee ({orbit.perigee_km:.1f} km)")
            else:
                reasons.append(f"Apogee delta {abs(orbit.apogee_km - target_alt_km):.1f} km exceeds {alt_tolerance_km} km tolerance")
        if not inc_met:
            reasons.append(f"Inclination delta {abs(orbit.inclination_deg - target_inc_deg):.1f}° exceeds {inc_tolerance_deg}° tolerance")

        return MissionRequirementCheck(
            target_altitude_km=target_alt_km,
            target_inclination_deg=target_inc_deg,
            achieved_perigee_km=orbit.perigee_km,
            achieved_apogee_km=orbit.apogee_km,
            achieved_inclination_deg=orbit.inclination_deg,
            altitude_met=alt_met,
            inclination_met=inc_met,
            overall_met=overall,
            reason="; ".join(reasons) if reasons else "Requirements met",
        )


@dataclass
class SimulationResult:
    """Complete result of one candidate trajectory simulation."""
    simulation_id: str
    parameters: SimulationParameters
    terminal_orbit: TerminalOrbit
    conjunction_summary: ConjunctionSummary
    requirement_check: MissionRequirementCheck
    duration_sec: float = 0.0
    status: SimulationStatus = SimulationStatus.ACCEPTABLE
    rejection_reason: RejectionReason = RejectionReason.NONE
    rejection_detail: str = ""
    score: float = 0.0  # Lower is better (transparent criteria)

    def compute_status_and_score(self):
        """Determine status and score from transparent criteria."""
        # 1. Hard safety filter: any conjunction < 5.0 km
        if self.conjunction_summary.high_risk_count > 0:
            self.status = SimulationStatus.REJECTED
            self.rejection_reason = RejectionReason.HIGH_RISK_CONJUNCTION
            obj_name = self.conjunction_summary.closest_object_name or f"NORAD-{self.conjunction_summary.closest_object_norad}"
            self.rejection_detail = (
                f"High-risk conjunction (< 5.0 km threshold): Miss distance {self.conjunction_summary.min_miss_distance_km:.2f} km "
                f"with {obj_name} (NORAD {self.conjunction_summary.closest_object_norad}) "
                f"at relative velocity {self.conjunction_summary.max_relative_velocity_kms:.2f} km/s."
            )
            self.score = 99999.0
            return

        # 2. Suborbital perigee check
        if self.terminal_orbit.perigee_km <= 0.0:
            self.status = SimulationStatus.REJECTED
            self.rejection_reason = RejectionReason.SUBORBITAL_TRAJECTORY
            self.rejection_detail = (
                f"Suborbital trajectory: Achieved perigee is {self.terminal_orbit.perigee_km:.1f} km "
                f"(below 0.0 km orbital insertion threshold; apogee: {self.terminal_orbit.apogee_km:.1f} km)."
            )
            self.score = 99998.0
            return

        # 3. Mission requirement check
        if not self.requirement_check.overall_met:
            self.status = SimulationStatus.REJECTED
            self.rejection_reason = RejectionReason.MISSION_REQUIREMENT_NOT_MET
            self.rejection_detail = (
                f"Mission requirements not met: {self.requirement_check.reason}. "
                f"Target: Alt {self.requirement_check.target_altitude_km:.1f} km, Inc {self.requirement_check.target_inclination_deg:.1f}°. "
                f"Achieved: Perigee {self.terminal_orbit.perigee_km:.1f} km, Apogee {self.terminal_orbit.apogee_km:.1f} km, Inc {self.terminal_orbit.inclination_deg:.1f}°."
            )
            self.score = 99997.0
            return

        # 4. Transparent scoring for acceptable simulations (0.0 is perfect, lower is better):
        # Primary penalty: conjunction risk exposure
        conj_score = (
            self.conjunction_summary.medium_risk_count * 20.0
            + self.conjunction_summary.low_risk_count * 5.0
        )
        # Secondary penalty: deviation from target altitude & inclination
        alt_delta = abs(self.terminal_orbit.apogee_km - self.requirement_check.target_altitude_km)
        inc_delta = abs(self.terminal_orbit.inclination_deg - self.requirement_check.target_inclination_deg)
        req_penalty = alt_delta * 0.1 + inc_delta * 2.0

        self.status = SimulationStatus.ACCEPTABLE
        self.rejection_reason = RejectionReason.NONE
        self.rejection_detail = "None"
        self.score = round(conj_score + req_penalty, 2)
